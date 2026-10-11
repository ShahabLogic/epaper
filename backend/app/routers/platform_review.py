"""The platform review queue: global drafts (school_id IS NULL), SuperAdmin only (R-53).

Owner decision (2026-10-10): global content needs global authority. A school cannot see or
approve these drafts, and a SuperAdmin acts on them through `PlatformScope`, never through a
school scope. Each action is audited with `scope: "platform"`.

Per-question actions: confirm (approve), reject (archive, with a reason), skip (no change, audited),
and set class (for a draft whose class is unassigned). Override is NOT built: the owner's text on
it was ambiguous and it needs its own decision (see the report).

Approval gate: a draft can be approved only once its class is one of 9-12. An unassigned draft
(for example a model paper whose header names no part) is held until a SuperAdmin assigns the
class. The gate lives here and in the bulk path, so a row cannot reach the bank without a class.

School drafts are never listed here. A school draft id is answered with 404, not 403, so
another school's draft is not disclosed.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app import marks_guard
from app.invitations import audit
from app.models import AuditLog, Question, User
from app.routers.review_bulk import apply_bulk_approve
from app.security import require_platform
from app.tenancy import PlatformScope

router = APIRouter(prefix="/api/super/review", tags=["platform-review"])

CLASSES = (9, 10, 11, 12)
UNASSIGNED_FLAG = "Class unknown — assign before approval."


def _global_drafts():
    return select(Question).where(Question.school_id.is_(None), Question.status == "draft")


def _filtered(*, source_dataset, source_type, subject, class_level, unassigned):
    stmt = _global_drafts()
    if source_dataset:
        stmt = stmt.where(Question.source_dataset == source_dataset)
    if source_type:
        stmt = stmt.where(Question.source_type == source_type)
    if subject:
        stmt = stmt.where(Question.subject == subject)
    if class_level is not None:
        stmt = stmt.where(Question.class_level == class_level)
    if unassigned:
        stmt = stmt.where(Question.class_level.not_in(CLASSES))
    return stmt


def _is_unassigned(q: Question) -> bool:
    return q.class_level not in CLASSES


def _item(q: Question) -> dict:
    unassigned = _is_unassigned(q)
    return {
        "id": q.id, "code": q.code, "subject": q.subject, "class_level": q.class_level,
        "unassigned": unassigned, "flag": UNASSIGNED_FLAG if unassigned else None,
        "source_dataset": q.source_dataset, "source_type": q.source_type, "tier": q.tier,
        "board": q.board, "year": q.year, "upstream_source_name": q.upstream_source_name,
        "source_note": q.source_note, "license": q.license, "batch": q.ingested_at,
        "stem": q.stem_ur or q.stem_en or "", "status": q.status,
    }


def _actor(db: Session, scope: PlatformScope) -> User:
    return db.get(User, scope.user_id)


def _fetch_global_draft(db: Session, scope: PlatformScope, question_id: int) -> Question:
    q = db.get(Question, question_id)
    if q is None:
        raise HTTPException(404, "Question not found")
    scope.assert_global(q)
    if q.status != "draft":
        raise HTTPException(409, f"Only a draft can be reviewed here (this one is {q.status})")
    return q


def _audit_action(db, scope, q, action, *, old, new, extra=None):
    detail = {"scope": "platform", "code": q.code, "old_status": old, "new_status": new,
              "class_level": q.class_level, "at": datetime.now(timezone.utc).isoformat()}
    if extra:
        detail.update(extra)
    audit(db, action=action, school_id=None, actor=_actor(db, scope), entity="question",
          entity_id=str(q.id), detail=detail)


@router.get("/summary")
def summary(scope: PlatformScope = Depends(require_platform), db: Session = Depends(get_db)):
    """The numbers for the /super card: total pending, and the breakdown by source."""
    rows = db.execute(
        select(Question.source_dataset, Question.source_type, func.count(Question.id))
        .where(Question.school_id.is_(None), Question.status == "draft")
        .group_by(Question.source_dataset, Question.source_type)
    ).all()
    by_dataset: dict[str, int] = {}
    by_type: dict[str, int] = {}
    total = 0
    for ds, st, n in rows:
        by_dataset[ds] = by_dataset.get(ds, 0) + int(n)
        by_type[st] = by_type.get(st, 0) + int(n)
        total += int(n)
    unassigned = db.execute(
        select(func.count(Question.id)).where(
            Question.school_id.is_(None), Question.status == "draft",
            Question.class_level.not_in(CLASSES))
    ).scalar_one()
    return {"pending": total, "unassigned": int(unassigned),
            "by_source_dataset": by_dataset, "by_source_type": by_type}


@router.get("/queue")
def queue(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    source_dataset: str | None = Query(None, max_length=120),
    source_type: str | None = Query(None, max_length=30),
    subject: str | None = Query(None, max_length=60),
    class_level: int | None = Query(None, ge=9, le=12),
    unassigned: bool = Query(False),
    scope: PlatformScope = Depends(require_platform),
    db: Session = Depends(get_db),
):
    base = _filtered(source_dataset=source_dataset, source_type=source_type, subject=subject,
                     class_level=class_level, unassigned=unassigned)
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
    rows = db.execute(base.order_by(Question.id).limit(page_size).offset((page - 1) * page_size)).scalars().all()
    return {"page": page, "page_size": page_size, "total": int(total),
            "pages": max(1, -(-int(total) // page_size)), "items": [_item(q) for q in rows]}


class BulkApproveIn(BaseModel):
    source_dataset: str | None = None
    source_type: str | None = None
    subject: str | None = None
    class_level: int | None = Field(None, ge=9, le=12)
    spot_check_n: int = Field(0, ge=0, le=500)
    spot_check_threshold: int = Field(20, ge=1, le=100000)
    seed: int | None = None


@router.post("/bulk/approve")
def bulk_approve(body: BulkApproveIn, scope: PlatformScope = Depends(require_platform),
                 db: Session = Depends(get_db)):
    """Same rule as the school queue (one implementation). Unassigned drafts are never bulk-approved."""
    if not (body.source_dataset or body.source_type or body.subject or body.class_level):
        raise HTTPException(422, "Choose at least one filter; a bulk approve with no filter is refused")
    base = _filtered(source_dataset=body.source_dataset, source_type=body.source_type,
                     subject=body.subject, class_level=body.class_level, unassigned=False)
    base = base.where(Question.class_level.in_(CLASSES))   # an unassigned draft is never bulk-approved
    candidates = list(db.execute(base.order_by(Question.id)).scalars().all())
    unassigned_left = db.execute(
        select(func.count()).select_from(_filtered(source_dataset=body.source_dataset,
                                                   source_type=body.source_type, subject=body.subject,
                                                   class_level=body.class_level, unassigned=True).subquery())
    ).scalar_one()
    out = apply_bulk_approve(db, candidates, spot_check_n=body.spot_check_n,
                             spot_check_threshold=body.spot_check_threshold, seed=body.seed)
    if candidates:
        audit(db, action="platform.review.bulk_approve", school_id=None, actor=_actor(db, scope),
              entity="question",
              detail={"scope": "platform", "count_approved": out["approved_count"],
                      "count_held": out["held_count"], "held_ids": sorted(out["held_set"]),
                      "unassigned_not_approved": int(unassigned_left),
                      "filter": {"source_dataset": body.source_dataset, "source_type": body.source_type,
                                 "subject": body.subject, "class_level": body.class_level},
                      "spot_check_n": body.spot_check_n, "seed": body.seed, "at": out["at"].isoformat()})
    db.commit()
    return {k: out[k] for k in ("approved_count", "held_count", "held_ids", "held_codes")} | {
        "unassigned_not_approved": int(unassigned_left)}


class ApproveIn(BaseModel):
    class_level: int | None = Field(None, ge=9, le=12, description="Required if the draft is unassigned.")
    marks_override_reason: str | None = Field(None, max_length=300,
                                              description="Required when the marks disagree with the pattern (R-66).")


@router.post("/{question_id}/approve")
def approve(question_id: int, body: ApproveIn | None = None,
            scope: PlatformScope = Depends(require_platform), db: Session = Depends(get_db)):
    q = _fetch_global_draft(db, scope, question_id)
    body = body or ApproveIn()
    old_class = q.class_level
    if body.class_level is not None:
        q.class_level = body.class_level
    if _is_unassigned(q):
        raise HTTPException(400, "Assign a class level before approval")
    marks_guard.block_and_persist(db, q, body.marks_override_reason)   # R-66
    q.status = "approved"
    q.updated_at = datetime.now(timezone.utc)
    _audit_action(db, scope, q, "platform.review.approve", old="draft", new="approved",
                  extra={"class_before": old_class})
    db.commit()
    db.refresh(q)
    return _item(q)


class RejectIn(BaseModel):
    reason: str = Field(min_length=5, max_length=300)


@router.post("/{question_id}/reject")
def reject(question_id: int, body: RejectIn, scope: PlatformScope = Depends(require_platform),
           db: Session = Depends(get_db)):
    """Archive, never delete: the row stays with its provenance (R-48 spirit, no hard delete)."""
    q = _fetch_global_draft(db, scope, question_id)
    now = datetime.now(timezone.utc)
    q.status = "archived"
    q.archived_at = now
    q.updated_at = now
    _audit_action(db, scope, q, "platform.review.reject", old="draft", new="archived",
                  extra={"reason": body.reason})
    db.commit()
    return _item(q)


@router.post("/{question_id}/skip")
def skip(question_id: int, scope: PlatformScope = Depends(require_platform), db: Session = Depends(get_db)):
    """No change to the row. Recorded, so 'skipped' is a decision and not a silent gap."""
    q = _fetch_global_draft(db, scope, question_id)
    _audit_action(db, scope, q, "platform.review.skip", old="draft", new="draft")
    db.commit()
    return {"id": q.id, "status": q.status, "skipped": True}


class ClassIn(BaseModel):
    class_level: int = Field(..., ge=9, le=12)


@router.patch("/{question_id}/class")
def set_class(question_id: int, body: ClassIn, scope: PlatformScope = Depends(require_platform),
              db: Session = Depends(get_db)):
    q = _fetch_global_draft(db, scope, question_id)
    old = q.class_level
    q.class_level = body.class_level
    q.updated_at = datetime.now(timezone.utc)
    _audit_action(db, scope, q, "platform.review.class_set", old="draft", new="draft",
                  extra={"class_before": old, "class_after": body.class_level})
    db.commit()
    return _item(q)


@router.get("/export-audit")
def export_audit(month: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
                                    description="YYYY-MM, e.g. 2026-10"),
                 scope: PlatformScope = Depends(require_platform), db: Session = Depends(get_db)):
    """CSV of every platform review action in a calendar month (UTC). Read-only."""
    rows = db.execute(
        select(AuditLog).where(AuditLog.action.like("platform.review.%")).order_by(AuditLog.created_at, AuditLog.id)
    ).scalars().all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["created_at_utc", "actor_email", "action", "entity", "entity_id", "code",
                "old_status", "new_status", "class_level", "detail_json"])
    n = 0
    for r in rows:
        ts = r.created_at
        if ts is None:
            continue
        if ts.tzinfo is not None:
            ts = ts.astimezone(timezone.utc)
        if ts.strftime("%Y-%m") != month:
            continue
        d = r.detail or {}
        w.writerow([ts.isoformat(), r.actor_email, r.action, r.entity or "", r.entity_id or "",
                    d.get("code", ""), d.get("old_status", ""), d.get("new_status", ""),
                    d.get("class_level", ""), json.dumps(d, ensure_ascii=False, sort_keys=True)])
        n += 1
    return Response(content=buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="platform-review-audit-{month}.csv"',
                             "X-Row-Count": str(n)})


@router.get("/{question_id}")
def detail(question_id: int, scope: PlatformScope = Depends(require_platform), db: Session = Depends(get_db)):
    q = db.get(Question, question_id)
    if q is None:
        raise HTTPException(404, "Question not found")
    scope.assert_global(q)
    out = _item(q)
    out["options"] = [{"label": o.label, "text": o.text, "is_correct": o.is_correct} for o in q.options]
    out["answer_ur"] = q.answer_ur
    out["answer_en"] = q.answer_en
    out["stem_en"] = q.stem_en
    return out
