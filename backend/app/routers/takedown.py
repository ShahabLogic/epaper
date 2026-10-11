"""Takedown — the mechanism behind `docs/TAKEDOWN.md`.

Slice 2.5 closes a gap that Slice 2 left open. Four slices of documentation promised
a 72-hour takedown procedure and named a purge endpoint that did not exist
(risk register R-13, R-47). This router is the endpoint.

The rules it is built on, all of them forced by the audit trail rather than by
convention:

1. **SuperAdmin only.** A school cannot purge the shared bank, and a school cannot
   purge content another school imported.
2. **Dry run by default.** `dry_run` defaults to True, so the shortest possible
   request is the safe one. Nothing is removed unless you say so twice.
3. **Never a hard delete.** A purged question keeps its row: papers reference it,
   the audit trail needs it, and a withdrawn claim has to be reversible. What
   changes is visibility (`Question.purged_at`), which `QuestionRepository.visible_to`
   already enforces in exactly one place.
4. **Papers are not destroyed.** A teacher does not lose their work because a
   rights-holder wrote to us. The slot is marked `source_removed`; the next export
   prints a notice where the question was, in every format, including the answer key
   and the QTI package.
5. **Every call is logged**, including the dry runs — an unanswered request is as
   much a part of the record as an executed one. The log table is append-only in the
   database, not merely by convention (R-48).

Not here, deliberately: bulk purging across sources (one call, one source — the audit
trail is clearer), email to the requester (needs SMTP, which we do not have), and a
public takedown form (the published contact address is enough for now).
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import licensing
from app.database import get_db
from app.invitations import audit
from app.models import Paper, PaperQuestion, PaperSection, Question, SourcePurge, User
from app.schemas import (
    PurgeRequest,
    ReinstateRequest,
    SourcePurgeOut,
)
from app.security import require_super_admin

router = APIRouter(prefix="/api/super", tags=["takedown"])

ACTION_DRY_RUN = "dry_run"
ACTION_PURGE = "purge"
ACTION_REINSTATE = "reinstate"

def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# source resolution
# ---------------------------------------------------------------------------
def _direct_matches(source_id: str, values: list[str]) -> list[str]:
    """Values equal to `source_id`. Covers sources we hold but never registered.

    A rights-holder does not have to be in our registry to be right. A teacher who
    imported questions from a commercial guide gives rows a source name of the form
    "Teacher import — <school>", and a claim about those rows must be actionable even
    though no JSON file mentions them.
    """
    needle = licensing._norm(source_id)
    if len(needle) < licensing._MIN_TOKEN:
        return []
    return [v for v in values if licensing._norm(v) == needle]


def resolve_source(db: Session, source_id: str) -> dict:
    """Map a URL `source_id` onto the question rows it covers.

    Returns a dict with `source_id`, `resolved_source_name`, `match_basis`,
    `registry_match` and `values` (the literal column values to match on).

    The registry half of this is `licensing.values_for`, the same function the public
    `/licenses` page uses to count a source's questions. One definition, because two
    would eventually disagree — and the disagreement would be between "what we told the
    public we hold" and "what a takedown can actually remove".

    Raises 404 when nothing we hold matches — an unknown source is not an empty purge,
    it is a request we cannot act on, and silently "succeeding" at removing nothing is
    how a takedown gets missed.
    """
    values = licensing.distinct_source_values(db)

    registry = licensing.values_for(db, source_id)
    if registry:
        entry = licensing.lookup(source_id)
        return {
            "source_id": source_id,
            "resolved_source_name": entry["name"],
            "match_basis": "registry",
            "registry_match": True,
            "values": registry,
        }

    direct = _direct_matches(source_id, values)
    if direct:
        return {
            "source_id": source_id,
            "resolved_source_name": direct[0],
            "match_basis": "database",
            "registry_match": False,
            "values": direct,
        }

    raise HTTPException(
        status.HTTP_404_NOT_FOUND,
        f"No questions in this installation match source {source_id!r}. "
        f"Sources we hold: {', '.join(values) or '(none)'}",
    )


def _matching_questions(db: Session, values: list[str], *, purged: Optional[bool] = None):
    clause = or_(
        Question.upstream_source_name.in_(values),
        Question.source_dataset.in_(values),
    )
    stmt = select(Question).where(clause)
    if purged is True:
        stmt = stmt.where(Question.purged_at.isnot(None))
    elif purged is False:
        stmt = stmt.where(Question.purged_at.is_(None))
    return stmt.order_by(Question.id)


# ---------------------------------------------------------------------------
# manifest
# ---------------------------------------------------------------------------
def manifest_hash(*, source_id: str, resolved_source_name: str,
                  question_ids: list[int], paper_ids: list[int]) -> str:
    """SHA-256 over the canonical manifest.

    Deliberately excludes the action, the reason, the requester and the timestamp:
    a dry run and the purge that confirms it must hash the SAME, or the hash cannot
    be used to prove that what was removed is what was previewed.
    """
    canonical = json.dumps(
        {
            "source_id": source_id,
            "resolved_source_name": resolved_source_name,
            "question_ids": sorted(int(i) for i in question_ids),
            "paper_ids": sorted(int(i) for i in paper_ids),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# routes
# ---------------------------------------------------------------------------
@router.post("/sources/{source_id}/purge")
def purge_source(
    source_id: str,
    payload: PurgeRequest,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Withdraw every question from one source. `dry_run` defaults to True.

    The response is identical either way, so a dry run is a rehearsal with the real
    numbers, not a different shape you have to translate.
    """
    src = resolve_source(db, source_id)
    values = src["values"]

    live = list(db.execute(_matching_questions(db, values, purged=False)).scalars().all())
    already = db.execute(
        select(func.count()).select_from(
            _matching_questions(db, values, purged=True).subquery()
        )
    ).scalar_one()

    question_ids = [q.id for q in live]
    by_status: dict[str, int] = {}
    for q in live:
        by_status[q.status] = by_status.get(q.status, 0) + 1

    paper_ids: list[int] = []
    exported = 0
    if question_ids:
        paper_ids = list(
            db.execute(
                # A slot knows its section, not its paper — join up one level.
                select(PaperSection.paper_id)
                .join(PaperQuestion, PaperQuestion.paper_section_id == PaperSection.id)
                .where(PaperQuestion.question_id.in_(question_ids))
                .distinct()
            ).scalars().all()
        )
        if paper_ids:
            exported = int(
                db.execute(
                    select(func.count())
                    .select_from(Paper)
                    .where(Paper.id.in_(paper_ids), Paper.last_exported_at.isnot(None))
                ).scalar_one()
            )

    manifest = manifest_hash(
        source_id=src["source_id"],
        resolved_source_name=src["resolved_source_name"],
        question_ids=question_ids,
        paper_ids=paper_ids,
    )

    if (
        not payload.dry_run
        and payload.confirm_manifest_hash
        and payload.confirm_manifest_hash != manifest
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The set of questions to purge has changed since the manifest you "
            f"confirmed was produced (expected {payload.confirm_manifest_hash}, "
            f"current {manifest}). Re-run the dry run and confirm again.",
        )

    action = ACTION_DRY_RUN if payload.dry_run else ACTION_PURGE
    slots_marked = 0

    # The audit row is written on the dry run too: an unanswered request is part of
    # the record. It is built once, here, so the executed purge cannot end up
    # recording different numbers from the preview it confirmed.
    row = SourcePurge(
        source_id=src["source_id"],
        resolved_source_name=src["resolved_source_name"],
        action=action,
        actor_user_id=admin.id,
        actor_email=admin.email,
        reason=payload.reason,
        requester=payload.requester,
        affected_count=len(live),
        manifest_hash=manifest,
        detail={
            "match_basis": src["match_basis"],
            "registry_match": src["registry_match"],
            "by_status": by_status,
            "papers_referencing": len(paper_ids),
            "papers_exported": exported,
            "question_ids": question_ids,
            "paper_ids": paper_ids,
        },
    )
    db.add(row)
    db.flush()

    if not payload.dry_run:
        now = _now()
        for q in live:
            q.purged_at = now
            q.purged_by = admin.id
            q.purge_reason = payload.reason
            q.purge_requester = payload.requester

        if question_ids:
            slots = db.execute(
                select(PaperQuestion).where(PaperQuestion.question_id.in_(question_ids))
            ).scalars().all()
            for slot in slots:
                slot.source_removed_at = now
                slot.purge_id = row.id
            slots_marked = len(slots)

    audit(db, action=f"source.{action}", actor=admin, entity="source",
          entity_id=src["source_id"],
          detail={"questions": len(live), "papers": len(paper_ids),
                  "manifest_hash": manifest, "requester": payload.requester})
    db.commit()

    return {
        "action": action,
        "dry_run": payload.dry_run,
        "purge_id": row.id,
        "created_at": row.created_at,
        "source_id": src["source_id"],
        "resolved_source_name": src["resolved_source_name"],
        "match_basis": src["match_basis"],
        "registry_match": src["registry_match"],
        "reason": payload.reason,
        "requester": payload.requester,
        "affected_count": len(live),
        "question_ids": question_ids,
        "by_status": by_status,
        "already_purged": int(already),
        "papers_referencing": len(paper_ids),
        "paper_ids": paper_ids,
        "papers_exported": exported,
        "export_tracking": "last_exported_at — a paper counts once, the first time "
                           "any format is downloaded; we do not count downloads",
        "slots_marked_source_removed": slots_marked,
        "manifest_hash": manifest,
        "reversible": True,
        "reverse_with": f"POST /api/super/sources/{src['source_id']}/reinstate",
    }


@router.post("/sources/{source_id}/reinstate")
def reinstate_source(
    source_id: str,
    payload: ReinstateRequest,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Reverse a purge — the claim was withdrawn, or made in error.

    `purge_id` narrows it to one purge event; without it, every question currently
    purged for this source comes back. Either way the question returns with its
    original status and tier, because neither was overwritten on the way out.
    """
    src = resolve_source(db, source_id)
    values = src["values"]

    stmt = _matching_questions(db, values, purged=True)

    if payload.purge_id is not None:
        row = db.get(SourcePurge, payload.purge_id)
        if row is None or row.action != ACTION_PURGE:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                f"Purge {payload.purge_id} does not exist or was not a purge; only a "
                "purge can be reinstated.",
            )
        ids = set((row.detail or {}).get("question_ids") or [])
        rows = [q for q in db.execute(stmt).scalars().all() if q.id in ids]
    else:
        rows = list(db.execute(stmt).scalars().all())

    question_ids = [q.id for q in rows]
    by_status: dict[str, int] = {}
    for q in rows:
        by_status[q.status] = by_status.get(q.status, 0) + 1
        q.purged_at = None
        q.purged_by = None
        q.purge_reason = None
        q.purge_requester = None

    paper_ids: list[int] = []
    slots_restored = 0
    if question_ids:
        paper_ids = list(
            db.execute(
                # A slot knows its section, not its paper — join up one level.
                select(PaperSection.paper_id)
                .join(PaperQuestion, PaperQuestion.paper_section_id == PaperSection.id)
                .where(PaperQuestion.question_id.in_(question_ids))
                .distinct()
            ).scalars().all()
        )
        slots = db.execute(
            select(PaperQuestion).where(
                PaperQuestion.question_id.in_(question_ids),
                PaperQuestion.source_removed_at.isnot(None),
                (PaperQuestion.purge_id == payload.purge_id)
                if payload.purge_id is not None
                else (PaperQuestion.purge_id.isnot(None)),
            )
        ).scalars().all()
        for slot in slots:
            slot.source_removed_at = None
            slot.purge_id = None
        slots_restored = len(slots)

    manifest = manifest_hash(
        source_id=src["source_id"],
        resolved_source_name=src["resolved_source_name"],
        question_ids=question_ids,
        paper_ids=paper_ids,
    )

    row = SourcePurge(
        source_id=src["source_id"],
        resolved_source_name=src["resolved_source_name"],
        action=ACTION_REINSTATE,
        actor_user_id=admin.id,
        actor_email=admin.email,
        reason=payload.reason,
        requester=None,
        affected_count=len(rows),
        manifest_hash=manifest,
        detail={
            "match_basis": src["match_basis"],
            "registry_match": src["registry_match"],
            "by_status": by_status,
            "papers_restored": len(paper_ids),
            "of_purge_id": payload.purge_id,
            "question_ids": question_ids,
            "paper_ids": paper_ids,
        },
    )
    db.add(row)
    db.flush()
    audit(db, action="source.reinstated", actor=admin, entity="source",
          entity_id=src["source_id"],
          detail={"questions": len(rows), "papers": len(paper_ids),
                  "reason": payload.reason})
    db.commit()

    return {
        "action": ACTION_REINSTATE,
        "dry_run": False,
        "purge_id": row.id,
        "created_at": row.created_at,
        "source_id": src["source_id"],
        "resolved_source_name": src["resolved_source_name"],
        "match_basis": src["match_basis"],
        "registry_match": src["registry_match"],
        "reason": payload.reason,
        "requester": None,
        "affected_count": len(rows),
        "question_ids": question_ids,
        "by_status": by_status,
        "already_purged": 0,
        "papers_referencing": len(paper_ids),
        "paper_ids": paper_ids,
        "slots_restored": slots_restored,
        "manifest_hash": manifest,
        "reversible": True,
        "reverse_with": f"POST /api/super/sources/{src['source_id']}/purge",
    }


@router.get("/purges", response_model=list[SourcePurgeOut])
def list_purges(
    limit: int = 100,
    source_id: Optional[str] = None,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """The takedown audit trail, newest first. Append-only — see R-48."""
    stmt = select(SourcePurge)
    if source_id:
        stmt = stmt.where(SourcePurge.source_id == source_id)
    rows = db.execute(stmt.order_by(SourcePurge.created_at.desc(), SourcePurge.id.desc())
                      .limit(min(limit, 500))).scalars().all()
    return rows


@router.get("/sources")
def list_sources(
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Every source we hold, with live and withdrawn counts — the list the takedown screen
    works from (D-12). Registry sources first, then any source that appears only in the
    database (a teacher import, for example). Read-only: nothing here changes a row.

    `source_id` is the value the purge and reinstate routes take, so the screen can act on
    what it shows without translating it.
    """
    registry_rows = licensing.registry(db)            # public tiers; live counts already
    covered: list[str] = []
    out = []
    for row in registry_rows:
        values = licensing.values_for(db, row["key"])
        covered.extend(values)
        purged = db.execute(
            select(func.count()).select_from(
                _matching_questions(db, values, purged=True).subquery()
            )
        ).scalar_one() if values else 0
        out.append(_source_row(db, row["key"], row["name"], "registry", row["tier"],
                               row["total_count"] + row["quarantined_count"],
                               row["quarantined_count"], int(purged),
                               values))

    for value in licensing.distinct_source_values(db):
        if value in covered:
            continue
        values = [value]
        live = db.execute(
            select(func.count()).select_from(_matching_questions(db, values, purged=False).subquery())
        ).scalar_one()
        purged = db.execute(
            select(func.count()).select_from(_matching_questions(db, values, purged=True).subquery())
        ).scalar_one()
        if not live and not purged:
            continue
        out.append(_source_row(db, value, value, "database", None, int(live), 0, int(purged),
                               values))
    return {"sources": out}


def _source_row(db: Session, source_id: str, name: str, basis: str, tier: Optional[str],
                live: int, quarantined: int, purged: int, values: list[str]) -> dict:
    last = db.execute(
        select(SourcePurge)
        .where(SourcePurge.source_id == source_id)
        .order_by(SourcePurge.created_at.desc(), SourcePurge.id.desc())
        .limit(1)
    ).scalars().first()
    return {
        "source_id": source_id,
        "name": name,
        "match_basis": basis,
        "tier": tier,
        "live_count": int(live),
        "quarantined_count": int(quarantined),
        "purged_count": int(purged),
        "values": values,
        "last_action": last.action if last else None,
        "last_action_at": last.created_at.isoformat() if last and last.created_at else None,
    }
