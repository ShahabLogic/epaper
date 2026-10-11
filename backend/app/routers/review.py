"""The review queue — what happens after a teacher flags a question.

A teacher flags an item from the question bank; that flag lands here, in the school's
own queue (never another school's). While a flag is open the question is held out of
new papers for that school, so flagging actually protects students rather than just
filing a note.

A reviewer has three honest options, and must pick one:

  * `fixed`    — the item was corrected (the correction can be applied in the same
                 call, so the reviewer does not have to fix it in one tab and resolve
                 it in another), the flag closes.
  * `kept`     — the item is fine as written; the flag is dismissed and the item
                 returns to the draw.
  * `archived` — the item should not be used at all; it is soft-deleted (papers that
                 already used it still print it).

Every decision is written to the audit log with who made it and why.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.invitations import audit
from app.models import Question, QuestionFlag, QuestionOption, User
from app.provenance import badge_for_question
from app.repository import QuestionRepository
from app.schemas import FlagOut, FlagResolve
from app.security import require_school_admin
from app.tenancy import TenantScope

router = APIRouter(prefix="/api/admin", tags=["review"])


def _flag_row(scope: TenantScope, db: Session, f: QuestionFlag, *, with_question: bool) -> FlagOut:
    out = FlagOut(
        id=f.id, question_id=f.question_id, question_code=f.question.code,
        reason=f.reason, comment=f.comment, status=f.status,
        resolution=f.resolution, resolution_note=f.resolution_note,
        reported_by=f.reporter.email if f.reporter else None,
        resolved_by=f.resolver.email if f.resolver else None,
        created_at=f.created_at, resolved_at=f.resolved_at,
    )
    if with_question:
        q = f.question
        out.question = {
            "id": q.id, "code": q.code, "item_type": q.item_type, "marks": q.marks,
            "class_level": q.class_level, "subject": q.subject,
            "chapter_no": q.chapter_no, "difficulty": q.difficulty,
            "bloom_level": q.bloom_level,
            "stem_en": q.stem_en, "stem_ur": q.stem_ur, "answer_en": q.answer_en,
            "options": [
                {"label": o.label, "text": o.text, "is_correct": o.is_correct}
                for o in q.options
            ],
            "editable": QuestionRepository.is_editable(scope, q),
            "badge": badge_for_question(q, scope.school_name),
            "slo_codes": [s.code for s in q.slos],
            # near-duplicates (risk register D-02) come with the flag, so a reviewer can
            # tell "wrong" apart from "we already have this one"
            "similar": [
                {"id": other.id, "code": other.code, "similarity": score,
                 "stem": other.stem_ur or other.stem_en, "status": other.status}
                for other, score in QuestionRepository.similar(scope, db, question=q)
            ],
        }
    return out


@router.get("/flags", response_model=list[FlagOut])
def list_flags(
    status: str = Query("open", pattern="^(open|resolved|dismissed|all)$"),
    limit: int = Query(50, le=200),
    scope: TenantScope = Depends(require_school_admin),
    db: Session = Depends(get_db),
):
    """This school's review queue. Another school's flags are not reachable from here."""
    stmt = (
        select(QuestionFlag)
        .where(QuestionFlag.school_id == scope.school_id)
        .options(
            selectinload(QuestionFlag.question).selectinload(Question.options),
            selectinload(QuestionFlag.question).selectinload(Question.slos),
            selectinload(QuestionFlag.reporter),
            selectinload(QuestionFlag.resolver),
        )
        .order_by(QuestionFlag.created_at.desc())
        .limit(limit)
    )
    if status != "all":
        stmt = stmt.where(QuestionFlag.status == status)
    rows = db.execute(stmt).scalars().all()
    return [_flag_row(scope, db, f, with_question=True) for f in rows]


@router.get("/flags/summary")
def flags_summary(
    scope: TenantScope = Depends(require_school_admin),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(QuestionFlag.status, QuestionFlag.reason)
        .where(QuestionFlag.school_id == scope.school_id)
    ).all()
    by_status: dict[str, int] = {}
    by_reason: dict[str, int] = {}
    for status, reason in rows:
        by_status[status] = by_status.get(status, 0) + 1
        if status == "open":
            by_reason[reason] = by_reason.get(reason, 0) + 1
    return {
        "open": by_status.get("open", 0),
        "resolved": by_status.get("resolved", 0),
        "dismissed": by_status.get("dismissed", 0),
        "open_by_reason": by_reason,
        "held_out_of_new_papers": by_status.get("open", 0),
    }


@router.post("/flags/{flag_id}/resolve", response_model=FlagOut)
def resolve_flag(
    flag_id: int,
    payload: FlagResolve,
    scope: TenantScope = Depends(require_school_admin),
    db: Session = Depends(get_db),
):
    """Close a flag. `fixed` may carry the correction and apply it in the same call."""
    flag = db.execute(
        select(QuestionFlag)
        .where(QuestionFlag.id == flag_id, QuestionFlag.school_id == scope.school_id)
        .options(selectinload(QuestionFlag.question).selectinload(Question.options))
    ).scalars().first()
    if flag is None:
        # 404, never 403: another school's flag id must not even be confirmed to exist
        raise HTTPException(404, "Flag not found")
    if flag.status != "open":
        raise HTTPException(409, "This flag has already been closed")

    q = flag.question
    if payload.resolution == "fixed" and payload.edits is not None:
        if not QuestionRepository.is_editable(scope, q):
            raise HTTPException(
                409,
                "This question is from the shared bank and cannot be edited here. "
                "Duplicate it into your school, fix the copy, then archive the shared "
                "row for your school by leaving the flag open.",
            )
        changes = payload.edits.model_dump(exclude_unset=True, exclude={"options", "slo_ids"})
        for key, value in changes.items():
            if key in QuestionRepository.EDITABLE_FIELDS:
                setattr(q, key, value)
        if payload.edits.options is not None:
            q.options.clear()
            for i, opt in enumerate(payload.edits.options):
                if opt.text.strip():
                    q.options.append(QuestionOption(
                        label=(opt.label or "ABCD"[i])[:2], text=opt.text.strip(),
                        is_correct=bool(opt.is_correct), sort_order=i,
                    ))
        q.updated_at = datetime.now(timezone.utc)

    if payload.resolution == "archived":
        # Only the school's own rows can be archived: the shared bank belongs to every
        # school, so one school cannot delete from it. The reviewer is told what to do
        # instead of the action quietly succeeding and doing nothing.
        if not QuestionRepository.is_editable(scope, q):
            raise HTTPException(
                409,
                "This is a shared-bank question; it cannot be archived for everyone. "
                "Duplicate it into your school and fix the copy, or resolve this flag "
                "as 'kept'.",
            )
        q.status = "archived"
        q.archived_at = datetime.now(timezone.utc)
        q.updated_at = q.archived_at

    flag.status = "resolved" if payload.resolution in ("fixed", "archived") else "dismissed"
    flag.resolution = payload.resolution
    if payload.note:
        flag.resolution_note = payload.note
    flag.resolved_by_user_id = scope.user_id
    flag.resolved_at = datetime.now(timezone.utc)

    audit(
        db, action=f"flag.{flag.status}", school_id=scope.school_id,
        actor=db.get(User, scope.user_id), entity="question_flag", entity_id=str(flag.id),
        detail={"resolution": payload.resolution, "question": q.code,
                "edited": bool(payload.edits)},
    )
    db.commit()
    db.refresh(flag)
    return _flag_row(scope, db, flag, with_question=False)
