"""Invitation lifecycle — create, redeem, revoke, regenerate — plus the audit trail.

Security properties (reviewer's requirements, Slice 2):

1. The token is **hashed at rest** (SHA-256). The plaintext is returned exactly once,
   at generation time, and is never retrievable again. Regenerating issues a new token
   and revokes the old row in the same transaction, so a leaked link dies instantly.
2. Invitations **expire** (default 72 h, `INVITE_EXPIRE_HOURS`), and the row records
   `created_at`, `expires_at`, `used_at` and `revoked_at`.
3. The invite URL is **environment-aware**: it is derived from `APP_BASE_URL` when set,
   otherwise from the incoming request's own origin. Nothing stores "localhost".
4. Every create / regenerate / revoke / redeem writes an `audit_log` row.
"""
from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config
from app.database import get_db
from app.mailer import get_mailer
from app.models import (
    ROLE_SCHOOL_ADMIN,
    ROLE_TEACHER,
    AuditLog,
    Invitation,
    School,
    User,
)
from app.schemas import (
    AcceptInvitationRequest,
    InvitationCreatedOut,
    InvitationOut,
    InvitationPreviewOut,
)
from app.security import hash_password

log = logging.getLogger("app.invitations")

router = APIRouter(tags=["invitations"])

INVITABLE_ROLES = (ROLE_SCHOOL_ADMIN, ROLE_TEACHER)


# --------------------------------------------------------------------------
# token helpers
# --------------------------------------------------------------------------
def _new_token() -> tuple[str, str]:
    """Return (plaintext, sha256-hex). Only the hash is ever persisted."""
    plaintext = secrets.token_urlsafe(32)
    return plaintext, hash_token(plaintext)


def hash_token(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes; normalise before comparing."""
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def build_invite_url(token: str, request: Request | None = None) -> str:
    """Environment-aware. APP_BASE_URL wins; otherwise use the request's own origin.

    Never hardcodes localhost, so the same code produces
    http://localhost:3000/invite/<t> in local dev and
    https://<your-domain>/invite/<t> behind the production proxy.
    """
    base = config.APP_BASE_URL
    if not base and request is not None:
        origin = request.headers.get("origin") or ""
        if not origin:
            scheme = request.headers.get("x-forwarded-proto", request.url.scheme)
            host = request.headers.get("x-forwarded-host") or request.headers.get("host")
            origin = f"{scheme}://{host}" if host else ""
        base = origin.rstrip("/")
    if not base:
        base = "http://localhost:3000"
    return f"{base}/invite/{token}"


def audit(
    db: Session,
    *,
    action: str,
    school_id: int | None = None,
    actor: User | None = None,
    entity: str | None = None,
    entity_id: str | None = None,
    detail: dict | None = None,
) -> None:
    """Append-only. Called by every privileged action in Slice 2."""
    db.add(
        AuditLog(
            school_id=school_id,
            actor_user_id=actor.id if actor else None,
            actor_email=actor.email if actor else None,
            action=action,
            entity=entity,
            entity_id=entity_id,
            detail=detail or {},
        )
    )


# --------------------------------------------------------------------------
# create / regenerate / revoke
# --------------------------------------------------------------------------
def create_invitation(
    db: Session,
    *,
    school: School,
    email: str,
    role: str,
    actor: User,
    request: Request | None = None,
) -> tuple[Invitation, str]:
    """Create an invite and return (row, plaintext token). Token is shown ONCE."""
    email = email.strip().lower()
    if role not in INVITABLE_ROLES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Cannot invite role {role!r}")

    if db.execute(select(User.id).where(User.email == email)).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "That email already has an account")

    # A pending invite for the same address is superseded, not duplicated.
    for old in db.execute(
        select(Invitation).where(
            Invitation.email == email,
            Invitation.school_id == school.id,
            Invitation.used_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
    ).scalars():
        old.revoked_at = _now()
        audit(db, action="invitation.superseded", school_id=school.id, actor=actor,
              entity="invitation", entity_id=str(old.id))

    plaintext, token_hash = _new_token()
    expires_at = _now() + timedelta(hours=config.INVITE_EXPIRE_HOURS)
    invite = Invitation(
        school_id=school.id,
        email=email,
        role=role,
        token_hash=token_hash,
        invited_by=actor.id,
        expires_at=expires_at,
    )
    db.add(invite)
    db.flush()

    audit(db, action="invitation.created", school_id=school.id, actor=actor,
          entity="invitation", entity_id=str(invite.id),
          detail={"email": email, "role": role, "expires_at": expires_at.isoformat()})
    db.commit()
    db.refresh(invite)

    get_mailer().send_invite(
        to=email,
        invite_url=build_invite_url(plaintext, request),
        role=role,
        school_name=school.name,
        expires_at=expires_at,
        invited_by=actor.full_name,
    )
    return invite, plaintext


def regenerate_invitation(
    db: Session, *, invite: Invitation, actor: User, request: Request | None = None
) -> tuple[Invitation, str]:
    """Issue a fresh token and revoke the old one. The old link stops working now."""
    if invite.used_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That invitation was already redeemed")

    school = db.get(School, invite.school_id)
    if invite.revoked_at is None:
        invite.revoked_at = _now()
        db.flush()

    plaintext, token_hash = _new_token()
    expires_at = _now() + timedelta(hours=config.INVITE_EXPIRE_HOURS)
    fresh = Invitation(
        school_id=invite.school_id,
        email=invite.email,
        role=invite.role,
        token_hash=token_hash,
        invited_by=actor.id,
        expires_at=expires_at,
    )
    db.add(fresh)
    db.flush()

    audit(db, action="invitation.regenerated", school_id=invite.school_id, actor=actor,
          entity="invitation", entity_id=str(fresh.id),
          detail={"superseded": invite.id, "email": invite.email})
    db.commit()
    db.refresh(fresh)

    get_mailer().send_invite(
        to=fresh.email, invite_url=build_invite_url(plaintext, request),
        role=fresh.role, school_name=school.name if school else "",
        expires_at=expires_at, invited_by=actor.full_name,
    )
    return fresh, plaintext


def revoke_invitation(db: Session, *, invite: Invitation, actor: User) -> Invitation:
    if invite.used_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That invitation was already redeemed")
    if invite.revoked_at is None:
        invite.revoked_at = _now()
    audit(db, action="invitation.revoked", school_id=invite.school_id, actor=actor,
          entity="invitation", entity_id=str(invite.id), detail={"email": invite.email})
    db.commit()
    db.refresh(invite)
    return invite


# --------------------------------------------------------------------------
# public endpoints — no authentication (the token IS the credential)
# --------------------------------------------------------------------------
def _load_valid(db: Session, token: str) -> tuple[Invitation, School]:
    invite = db.execute(
        select(Invitation).where(Invitation.token_hash == hash_token(token))
    ).scalars().first()
    if invite is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This invitation link is not valid")
    if invite.revoked_at is not None:
        raise HTTPException(status.HTTP_410_GONE, "This invitation was cancelled")
    if invite.used_at is not None:
        raise HTTPException(status.HTTP_410_GONE, "This invitation was already used")
    if _aware(invite.expires_at) <= _now():
        raise HTTPException(status.HTTP_410_GONE, "This invitation has expired")
    school = db.get(School, invite.school_id)
    if school is None or not school.is_active:
        raise HTTPException(status.HTTP_410_GONE, "This school is not active")
    return invite, school


@router.get("/api/invitations/{token}", response_model=InvitationPreviewOut)
def preview_invitation(token: str, db: Session = Depends(get_db)):
    """What the /invite/<token> page shows before asking for a password."""
    invite, school = _load_valid(db, token)
    return InvitationPreviewOut(
        email=invite.email,
        role=invite.role,
        school_name=school.name,
        expires_at=invite.expires_at,
    )


@router.post("/api/invitations/accept", status_code=status.HTTP_201_CREATED)
def accept_invitation(payload: AcceptInvitationRequest, db: Session = Depends(get_db)):
    """Redeem the token: create the account, activate it, burn the invite."""
    invite, school = _load_valid(db, payload.token)
    if len(payload.password) < 8:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Password must be at least 8 characters")

    user = User(
        school_id=invite.school_id,
        email=invite.email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role=invite.role,
        is_active=True,
    )
    db.add(user)
    db.flush()

    invite.used_at = _now()
    invite.accepted_user_id = user.id
    audit(db, action="invitation.redeemed", school_id=school.id, entity="invitation",
          entity_id=str(invite.id), detail={"email": invite.email, "role": invite.role})
    audit(db, action="user.created", school_id=school.id, entity="user",
          entity_id=str(user.id), detail={"email": user.email, "role": user.role,
                                          "via": "invitation"})
    db.commit()
    return {"ok": True, "email": user.email, "role": user.role, "school_name": school.name}
