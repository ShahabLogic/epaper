"""Tier B — the quarantined third-party pool, and the licence registry behind it.

Confirmed spec (2026-10-07):

* **Quarantined by default.** No teacher, SchoolAdmin or Student can see, search,
  filter or generate from it until it is enabled.
* **Per-school, SchoolAdmin-only.** No teacher-level toggle, no cross-school sharing,
  no automatic enabling by plan.
* **Enabling requires an on-screen liability disclaimer** whose text is versioned.
  Acceptance is logged with user_id, school_id, timestamp, IP, user_agent and
  disclaimer_version. A new version force re-acceptance before Tier B stays on.
* **Teachers only** see Tier B content; students never do.
* **Disabling is immediate** — no new paper draws from the pool, but papers already
  generated stay viewable, badge and all.
* **Every use is marked** (`tier_b_usage`) and every paper discloses the pool state.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config, licensing
from app.database import get_db
from app.invitations import audit
from app.models import Question, School, TierBConsent, TierBUsage, User
from app.security import require_school_admin
from app.tenancy import TenantScope

router = APIRouter(prefix="/api/admin", tags=["tier-b"])


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _client_ip(request: Request) -> str | None:
    """Real client address. Caddy/Cloudflare sit in front in production, so the
    forwarded header wins; otherwise fall back to the socket peer."""
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()[:64]
    real = request.headers.get("x-real-ip")
    if real:
        return real.strip()[:64]
    return request.client.host if request.client else None


def _user_agent(request: Request) -> str | None:
    ua = request.headers.get("user-agent")
    return ua[:300] if ua else None


def _state(scope: TenantScope, db: Session) -> dict:
    school = db.get(School, scope.school_id)
    consent = db.execute(
        select(TierBConsent)
        .where(TierBConsent.school_id == scope.school_id)
        .order_by(TierBConsent.accepted_at.desc())
    ).scalars().first()
    return {
        "enabled": bool(school.enable_tier_b_pool),
        "active": bool(school.tier_b_active),
        "required_version": config.TIER_B_DISCLAIMER_VERSION,
        "accepted_version": school.tier_b_disclaimer_version,
        "accepted_at": school.tier_b_accepted_at,
        "accepted_by": consent.user_id if consent else None,
        "needs_reacceptance": bool(
            school.enable_tier_b_pool
            and school.tier_b_disclaimer_version != config.TIER_B_DISCLAIMER_VERSION
        ),
        "disclaimer": {
            "title": config.TIER_B_DISCLAIMER_TITLE,
            "text": config.TIER_B_DISCLAIMER_TEXT,
            "version": config.TIER_B_DISCLAIMER_VERSION,
        },
        "question_count": db.execute(
            select(func.count()).select_from(Question).where(Question.tier == "B")
        ).scalar_one(),
        "uses_recorded": db.execute(
            select(func.count()).select_from(TierBUsage)
            .where(TierBUsage.school_id == scope.school_id)
        ).scalar_one(),
    }


# ---------------------------------------------------------------------------
# endpoints
# ---------------------------------------------------------------------------
class TierBAction(BaseModel):
    disclaimer_version: str = Field(description="The version the admin was shown")
    acknowledged: bool = Field(
        default=False,
        description="Must be true. The API refuses a bare enable with no acknowledgement.",
    )


@router.get("/tier-b")
def tier_b_state(scope: TenantScope = Depends(require_school_admin), db: Session = Depends(get_db)):
    return _state(scope, db)


@router.get("/sources")
def sources(scope: TenantScope = Depends(require_school_admin), db: Session = Depends(get_db)):
    school = db.get(School, scope.school_id)
    return {
        "school": {"id": school.id, "name": school.name},
        "tier_b": _state(scope, db),
        "sources": licensing.registry(db, school),
    }


@router.post("/tier-b/enable")
def enable_tier_b(
    payload: TierBAction,
    request: Request,
    scope: TenantScope = Depends(require_school_admin),
    db: Session = Depends(get_db),
):
    """Turn the pool on. Requires the acknowledgement — there is no silent path."""
    if not payload.acknowledged:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "The liability disclaimer must be acknowledged before Tier B can be enabled.",
        )
    if payload.disclaimer_version != config.TIER_B_DISCLAIMER_VERSION:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The disclaimer has been updated. Reload the page and read the current version.",
        )

    school = db.get(School, scope.school_id)
    actor = db.get(User, scope.user_id)
    ip, ua = _client_ip(request), _user_agent(request)
    now = datetime.now(timezone.utc)

    db.add(
        TierBConsent(
            school_id=school.id,
            user_id=actor.id,
            disclaimer_version=payload.disclaimer_version,
            accepted_at=now,
            ip_address=ip,
            user_agent=ua,
        )
    )
    school.enable_tier_b_pool = True
    school.tier_b_disclaimer_version = payload.disclaimer_version
    school.tier_b_accepted_at = now
    audit(
        db, action="tier_b.enabled", school_id=school.id, actor=actor,
        entity="school", entity_id=str(school.id),
        detail={
            "disclaimer_version": payload.disclaimer_version,
            "accepted_at": now.isoformat(),
            "ip_address": ip,
            "user_agent": ua,
            "user_id": actor.id,
        },
    )
    db.commit()
    return _state(scope, db)


@router.post("/tier-b/disable")
def disable_tier_b(
    request: Request,
    scope: TenantScope = Depends(require_school_admin),
    db: Session = Depends(get_db),
):
    """Immediate. Existing papers keep their Tier B questions — nothing is rewritten."""
    school = db.get(School, scope.school_id)
    actor = db.get(User, scope.user_id)
    ip, ua = _client_ip(request), _user_agent(request)

    school.enable_tier_b_pool = False
    audit(
        db, action="tier_b.disabled", school_id=school.id, actor=actor,
        entity="school", entity_id=str(school.id),
        detail={
            "disclaimer_version": school.tier_b_disclaimer_version,
            "disabled_at": datetime.now(timezone.utc).isoformat(),
            "ip_address": ip,
            "user_agent": ua,
            "user_id": actor.id,
        },
    )
    db.commit()
    return _state(scope, db)
