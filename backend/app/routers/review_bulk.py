"""Phase F: the review queue, paginated, with bulk approve (spot-check) and bulk reject.

Who sees what: the queue is the school's own drafts (school_id = scope.school_id), exactly as the
existing AI review queue. Global drafts (school_id NULL) are NOT visible here: nothing in the app
reviews them yet (open decision for the owner; see the report).

Rules:
* Nothing is approved automatically. Bulk approve is a human request; it approves the matching
  drafts except the spot-check sample, which is held back and stays a draft.
* A batch at or above `spot_check_threshold` must hold back at least one sample.
* Bulk reject requires at least one filter and a reason. It archives (soft); it never deletes.
* Every bulk action writes one audit row: actor, count, filter, held ids, timestamp.
"""
from __future__ import annotations

import random
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app import marks_guard
from app.invitations import audit
from app.models import Question, User
from app.security import require_teacher
from app.tenancy import TenantScope, scoped_clause

router = APIRouter(prefix="/api/review", tags=["review"])


def _queue(scope: TenantScope, *, source_type: str | None, board: str | None, batch: str | None):
    stmt = select(Question).where(
        scoped_clause(Question.school_id, scope, include_global=False),
        Question.status == "draft",
    )
    if source_type:
        stmt = stmt.where(Question.source_type == source_type)
    if board:
        stmt = stmt.where(Question.board == board)
    if batch:
        stmt = stmt.where(Question.ingested_at == batch)
    return stmt


def _filter_detail(source_type, board, batch) -> dict:
    return {"source_type": source_type, "board": board, "batch": batch}


def _actor(db: Session, scope: TenantScope) -> User:
    return db.get(User, scope.user_id)


@router.get("/queue")
def review_queue(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    source_type: str | None = Query(None, max_length=30),
    board: str | None = Query(None, max_length=60),
    batch: str | None = Query(None, max_length=60, description="ingested_at value that identifies a batch"),
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    base = _queue(scope, source_type=source_type, board=board, batch=batch)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    rows = db.execute(base.order_by(Question.id).limit(page_size).offset((page - 1) * page_size)).scalars().all()
    return {
        "page": page, "page_size": page_size, "total": int(total),
        "pages": max(1, -(-int(total) // page_size)),
        "items": [{"id": q.id, "code": q.code, "subject": q.subject, "class_level": q.class_level,
                   "source_type": q.source_type, "board": q.board, "year": q.year, "batch": q.ingested_at,
                   "stem": q.stem_ur or q.stem_en or ""} for q in rows],
    }


@router.get("/batches")
def review_batches(scope: TenantScope = Depends(require_teacher), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Question.ingested_at, Question.source_type, func.count(Question.id))
        .where(scoped_clause(Question.school_id, scope, include_global=False), Question.status == "draft")
        .group_by(Question.ingested_at, Question.source_type)
        .order_by(Question.ingested_at)
    ).all()
    return [{"batch": b, "source_type": s, "count": int(n)} for b, s, n in rows]


class BulkApproveIn(BaseModel):
    source_type: str | None = None
    board: str | None = None
    batch: str | None = None
    spot_check_n: int = Field(0, ge=0, le=500)
    spot_check_threshold: int = Field(20, ge=1, le=100000)
    seed: int | None = None


def apply_bulk_approve(db: Session, candidates: list[Question], *, spot_check_n: int,
                       spot_check_threshold: int, seed: int | None) -> dict:
    """The one bulk-approve rule, shared by the school queue and the platform queue (R-53).

    A batch at or above `spot_check_threshold` must hold back at least one sample. The held
    rows stay drafts. The caller writes the audit row, because the scope and the action name differ.
    """
    # R-66: a draft whose marks disagree with the governing pattern cannot be approved in bulk.
    # It stays a draft and is reported, so it is never silently approved or silently dropped.
    blocked = [q for q in candidates if marks_guard.is_blocked(q)]
    blocked_ids = {q.id for q in blocked}
    candidates = [q for q in candidates if q.id not in blocked_ids]
    blocked_extra = {"blocked_marks_ids": sorted(blocked_ids),
                     "blocked_marks_codes": sorted(q.code for q in blocked)}
    if not candidates:
        return {"approved_count": 0, "held_count": 0, "held_ids": [], "held_codes": [], "held_set": set(),
                **blocked_extra}
    if len(candidates) >= spot_check_threshold and spot_check_n == 0:
        raise HTTPException(422, f"A batch of {len(candidates)} (threshold {spot_check_threshold}) "
                                 "needs a spot-check sample: set spot_check_n")
    k = min(spot_check_n, len(candidates))
    held = random.Random(seed).sample(candidates, k) if k else []
    held_ids = {q.id for q in held}
    now = datetime.now(timezone.utc)
    approved = 0
    for q in candidates:
        if q.id in held_ids:
            continue
        q.status = "approved"
        q.updated_at = now
        approved += 1
    held_sorted = sorted(held, key=lambda q: q.id)
    return {"approved_count": approved, "held_count": len(held_ids),
            "held_ids": [q.id for q in held_sorted], "held_codes": [q.code for q in held_sorted],
            "held_set": held_ids, "at": now, **blocked_extra}


@router.post("/bulk/approve")
def bulk_approve(body: BulkApproveIn, scope: TenantScope = Depends(require_teacher),
                 db: Session = Depends(get_db)):
    if not (body.source_type or body.board or body.batch):
        raise HTTPException(422, "Choose at least one filter (source type, board or batch)")
    candidates = db.execute(_queue(scope, source_type=body.source_type, board=body.board,
                                   batch=body.batch).order_by(Question.id)).scalars().all()
    out = apply_bulk_approve(db, list(candidates), spot_check_n=body.spot_check_n,
                             spot_check_threshold=body.spot_check_threshold, seed=body.seed)
    if not candidates:
        return {k: out[k] for k in ("approved_count", "held_count", "held_ids", "held_codes",
                                    "blocked_marks_ids", "blocked_marks_codes")}
    audit(db, action="review.bulk_approve", school_id=scope.school_id, actor=_actor(db, scope), entity="question",
          detail={"count_approved": out["approved_count"], "count_held": out["held_count"],
                  "held_ids": sorted(out["held_set"]), "filter": _filter_detail(body.source_type, body.board, body.batch),
                  "spot_check_n": body.spot_check_n, "seed": body.seed, "at": out["at"].isoformat()})
    db.commit()
    return {k: out[k] for k in ("approved_count", "held_count", "held_ids", "held_codes",
                                "blocked_marks_ids", "blocked_marks_codes")}


class BulkRejectIn(BaseModel):
    source_type: str | None = None
    board: str | None = None
    batch: str | None = None
    reason: str = Field(min_length=5, max_length=300)


@router.post("/bulk/reject")
def bulk_reject(body: BulkRejectIn, scope: TenantScope = Depends(require_teacher),
                db: Session = Depends(get_db)):
    if not (body.source_type or body.board or body.batch):
        raise HTTPException(422, "Choose at least one filter; a reject with no filter is refused")
    rows = db.execute(_queue(scope, source_type=body.source_type, board=body.board,
                             batch=body.batch)).scalars().all()
    now = datetime.now(timezone.utc)
    for q in rows:
        q.status = "archived"          # soft: the row stays, with its provenance
        q.archived_at = now
        q.updated_at = now
    audit(db, action="review.bulk_reject", school_id=scope.school_id, actor=_actor(db, scope),
          entity="question",
          detail={"count_rejected": len(rows), "filter": _filter_detail(body.source_type, body.board, body.batch),
                  "reason": body.reason, "ids": sorted(q.id for q in rows), "at": now.isoformat()})
    db.commit()
    return {"rejected_count": len(rows)}
