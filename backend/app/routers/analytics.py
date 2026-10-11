"""SchoolAdmin analytics and the near-duplicate review (Slice 7, D-02).

Everything here is scoped to one school. A SchoolAdmin sees their own bank (their rows plus
the shared board bank), their own teachers, and their own papers. Nothing crosses a tenant.

* `GET  /api/admin/analytics`        — bank composition, the chapter × Bloom heat-map, question
                                       usage, and per-teacher stats.
* `GET  /api/admin/duplicates`       — near-duplicate pairs still awaiting a decision.
* `POST /api/admin/duplicates/decide`— record a ruling on one pair. `keep_both` records that the
                                       two are distinct. `archive_low` / `archive_high` soft-archive
                                       one copy, and only when this school may edit it. A shared
                                       board question is never archived by a school.

Decisions are append-only (R-48). A pair with a decision leaves the queue; the decision stays
in the record.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.invitations import audit
from app.models import DuplicateDecision, Paper, Question, QuestionFlag, User
from app.repository import QuestionRepository, stem_tokens
from app.routers.questions import CHAPTER_TITLES
from app.schemas import BLOOM_LABELS
from app.security import require_school_admin
from app.tenancy import TenantScope

router = APIRouter(prefix="/api/admin", tags=["analytics"])

#: Jaccard threshold, the same one `QuestionRepository.similar` uses.
DUPLICATE_THRESHOLD = 0.55
DECISIONS = ("keep_both", "archive_low", "archive_high")


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


# ---------------------------------------------------------------------------
# analytics
# ---------------------------------------------------------------------------
def _bank_composition(scope: TenantScope, db: Session) -> dict:
    visible = QuestionRepository.visible_to(scope).with_only_columns(
        Question.id, Question.school_id
    ).subquery()
    rows = db.execute(select(visible.c.school_id)).all()
    shared = sum(1 for (sid,) in rows if sid is None)
    own = sum(1 for (sid,) in rows if sid is not None)
    archived_own = int(db.execute(
        select(func.count(Question.id)).where(
            Question.school_id == scope.school_id, Question.archived_at.isnot(None),
            Question.purged_at.is_(None),
        )
    ).scalar_one())
    return {"visible": len(rows), "shared": shared, "own": own, "archived_own": archived_own}


def _heatmap(scope: TenantScope, db: Session) -> dict:
    """Chapter × Bloom level counts over the visible bank (class 9 Physics, like the rest of
    the bank). Each cell is an honest count, so a teacher can see where the bank is thin."""
    stmt = (
        QuestionRepository.visible_to(scope)
        .where(Question.class_level == 9, Question.subject == "Physics")
        .with_only_columns(Question.chapter_no, Question.bloom_level, func.count(Question.id))
        .group_by(Question.chapter_no, Question.bloom_level)
    )
    counts: dict[tuple[int, int], int] = {}
    for chapter, bloom, n in db.execute(stmt).all():
        counts[(int(chapter), int(bloom or 1))] = int(n)
    chapters = sorted(CHAPTER_TITLES)
    cells = [[counts.get((c, b), 0) for b in range(1, 7)] for c in chapters]
    return {
        "chapters": [{"chapter_no": c, "title": CHAPTER_TITLES[c]} for c in chapters],
        "bloom_levels": [{"level": b, "label": BLOOM_LABELS[b]} for b in range(1, 7)],
        "cells": cells,
        "max": max((max(row) for row in cells), default=0),
    }


def _usage(scope: TenantScope, db: Session) -> dict:
    visible = QuestionRepository.visible_to(scope).subquery()
    base = select(Question).join(visible, visible.c.id == Question.id)
    used = db.execute(
        select(func.count()).select_from(base.where(Question.usage_count > 0).subquery())
    ).scalar_one()
    never = db.execute(
        select(func.count()).select_from(base.where(Question.usage_count == 0).subquery())
    ).scalar_one()
    top_rows = db.execute(
        base.where(Question.usage_count > 0)
        .order_by(Question.usage_count.desc(), Question.code)
        .limit(15)
    ).scalars().all()
    papers = int(db.execute(
        select(func.count(Paper.id)).where(Paper.school_id == scope.school_id)
    ).scalar_one())
    return {
        "papers": papers,
        "questions_used": int(used),
        "never_used": int(never),
        "top": [
            {"id": q.id, "code": q.code, "chapter_no": q.chapter_no, "item_type": q.item_type,
             "usage_count": q.usage_count, "last_used_at": _iso(q.last_used_at),
             "shared": q.school_id is None}
            for q in top_rows
        ],
    }


def _teachers(scope: TenantScope, db: Session) -> list[dict]:
    users = db.execute(
        select(User).where(User.school_id == scope.school_id,
                           User.role.in_(("teacher", "school_admin")))
        .order_by(User.full_name, User.id)
    ).scalars().all()
    out = []
    for u in users:
        mine = db.execute(
            select(Paper).where(Paper.school_id == scope.school_id, Paper.created_by == u.id)
        ).scalars().all()
        exported = sum(1 for p in mine if p.last_exported_at is not None)
        last = max((p.created_at for p in mine if p.created_at), default=None)
        flags = db.execute(
            select(func.count(QuestionFlag.id)).where(
                QuestionFlag.school_id == scope.school_id,
                QuestionFlag.flagged_by_user_id == u.id,
            )
        ).scalar_one()
        authored = db.execute(
            select(func.count(Question.id)).where(
                Question.school_id == scope.school_id, Question.created_by_user_id == u.id,
                Question.archived_at.is_(None), Question.purged_at.is_(None),
            )
        ).scalar_one()
        out.append({
            "user_id": u.id, "full_name": u.full_name, "email": u.email, "role": u.role,
            "papers_created": len(mine), "papers_exported": exported,
            "last_paper_at": _iso(last), "flags_raised": int(flags),
            "questions_authored": int(authored),
        })
    return out


@router.get("/analytics")
def analytics(scope: TenantScope = Depends(require_school_admin), db: Session = Depends(get_db)):
    """What this school's bank and staff look like. Read-only."""
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "school": scope.school_name,
        "bank": _bank_composition(scope, db),
        "heatmap": _heatmap(scope, db),
        "usage": _usage(scope, db),
        "teachers": _teachers(scope, db),
    }


# ---------------------------------------------------------------------------
# near-duplicate review
# ---------------------------------------------------------------------------
def _latest_decisions(scope: TenantScope, db: Session) -> dict[tuple[int, int], DuplicateDecision]:
    rows = db.execute(
        select(DuplicateDecision)
        .where(DuplicateDecision.school_id == scope.school_id)
        .order_by(DuplicateDecision.created_at, DuplicateDecision.id)
    ).scalars().all()
    latest: dict[tuple[int, int], DuplicateDecision] = {}
    for row in rows:                       # oldest first, so the last write wins
        latest[(row.question_low_id, row.question_high_id)] = row
    return latest


def _find_pairs(scope: TenantScope, db: Session) -> list[tuple[Question, Question, float]]:
    """Every pair of visible questions that share a class/subject/item type and score at
    or above the threshold. Computed once over the visible set, not one query per row."""
    rows = db.execute(
        QuestionRepository.visible_to(scope)
        .where(Question.class_level == 9, Question.subject == "Physics")
        .options(selectinload(Question.options))
        .order_by(Question.id)
    ).scalars().all()
    tokens = {q.id: stem_tokens(q.stem_ur or q.stem_en) for q in rows}
    pairs = []
    for i, a in enumerate(rows):
        ta = tokens[a.id]
        if not ta:
            continue
        for b in rows[i + 1:]:
            if a.item_type != b.item_type:
                continue
            tb = tokens[b.id]
            if not tb:
                continue
            score = len(ta & tb) / len(ta | tb)
            if score >= DUPLICATE_THRESHOLD:
                pairs.append((a, b, round(score, 3)))
    return sorted(pairs, key=lambda p: -p[2])


def _question_brief(q: Question, scope: TenantScope) -> dict:
    return {
        "id": q.id, "code": q.code, "chapter_no": q.chapter_no, "item_type": q.item_type,
        "stem": q.stem_ur or q.stem_en or "", "is_urdu": bool(q.stem_ur),
        "source_type": q.source_type, "tier": q.tier, "status": q.status,
        "shared": q.school_id is None,
        "editable": q.school_id is not None and q.school_id == scope.school_id,
        "options": [{"label": o.label, "text": o.text, "is_correct": o.is_correct}
                    for o in q.options],
    }


DECIDED_LIMIT = 50


@router.get("/duplicates")
def duplicate_queue(scope: TenantScope = Depends(require_school_admin),
                    db: Session = Depends(get_db),
                    limit: int = Query(25, ge=1, le=200)):
    """Near-duplicate pairs still awaiting a ruling, plus the ones already decided.

    Both lists are capped and come most-similar first; the totals say how many exist. A
    school whose questions share templated wording can produce thousands of pairs (the
    dev DB, after test fixtures, produced 4,077), and the page must stay usable.

    The decided list is read from the decision rows, not from the visible pairs: once a
    copy is archived it leaves the bank, and the record of the decision must not vanish
    with it.
    """
    decided = _latest_decisions(scope, db)
    open_pairs = []
    for a, b, score in _find_pairs(scope, db):
        if (a.id, b.id) in decided:
            continue
        open_pairs.append({"low": _question_brief(a, scope), "high": _question_brief(b, scope),
                           "similarity": score})

    closed = []
    for (low_id, high_id), d in sorted(decided.items(), key=lambda kv: -kv[1].id):
        low, high = db.get(Question, low_id), db.get(Question, high_id)
        if low is None or high is None:
            continue
        closed.append({
            "low": {**_question_brief(low, scope), "archived": bool(low.archived_at)},
            "high": {**_question_brief(high, scope), "archived": bool(high.archived_at)},
            "similarity": d.similarity,
            "decision": {"decision": d.decision, "note": d.note,
                         "actor_email": d.actor_email, "at": _iso(d.created_at)},
        })
    return {
        "threshold": DUPLICATE_THRESHOLD,
        "open": open_pairs[:limit],
        "open_total": len(open_pairs),
        "decided": closed[:DECIDED_LIMIT],
        "decided_total": len(closed),
    }


class DuplicateDecideIn(BaseModel):
    low_id: int
    high_id: int
    decision: str = Field(pattern="^(keep_both|archive_low|archive_high)$")
    note: Optional[str] = Field(default=None, max_length=1000)


@router.post("/duplicates/decide", status_code=status.HTTP_201_CREATED)
def decide_duplicate(payload: DuplicateDecideIn,
                     scope: TenantScope = Depends(require_school_admin),
                     db: Session = Depends(get_db)):
    if payload.low_id >= payload.high_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "A pair is stored low-id first; send low_id < high_id.")
    # A pair the school cannot see is a 404, the same as any other tenant-scoped row.
    # Archived copies still count: a school may record a ruling on a pair it already archived
    # from. Purged rows never do.
    vis = QuestionRepository.visible_to(scope, include_archived=True).with_only_columns(
        Question.id).subquery()
    visible_ids = set(db.execute(
        select(Question.id).where(
            Question.id.in_([payload.low_id, payload.high_id]),
            Question.id.in_(select(vis.c.id)),
        )
    ).scalars().all())
    if visible_ids != {payload.low_id, payload.high_id}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    qlow = db.get(Question, payload.low_id)
    qhigh = db.get(Question, payload.high_id)
    ta, tb = stem_tokens(qlow.stem_ur or qlow.stem_en), stem_tokens(qhigh.stem_ur or qhigh.stem_en)
    similarity = round(len(ta & tb) / len(ta | tb), 3) if (ta | tb) else None
    if payload.decision != "keep_both":
        target = qlow if payload.decision == "archive_low" else qhigh
        if target.school_id is None or target.school_id != scope.school_id:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"{target.code} is a shared board question. A school cannot archive it; "
                "choose 'keep both' or archive the copy your school owns.",
            )

    actor = db.get(User, scope.user_id)
    if payload.decision != "keep_both":
        target = qlow if payload.decision == "archive_low" else qhigh
        if target.archived_at is None:
            QuestionRepository.archive(scope, db, question_id=target.id, user_id=scope.user_id)

    row = DuplicateDecision(
        school_id=scope.school_id, question_low_id=payload.low_id,
        question_high_id=payload.high_id, decision=payload.decision,
        similarity=similarity, note=payload.note,
        actor_user_id=scope.user_id, actor_email=actor.email if actor else None,
    )
    db.add(row)
    audit(db, action=f"duplicate.{payload.decision}", school_id=scope.school_id, actor=actor,
          entity="question_pair", entity_id=f"{payload.low_id}-{payload.high_id}",
          detail={"note": payload.note})
    db.commit()
    return {"decision": row.decision, "at": _iso(row.created_at),
            "archived": payload.decision != "keep_both"}
