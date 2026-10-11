"""The tagging review queue on /admin/review — Package B, steps e–f.

Reads and decisions are scoped like the rest of the bank: a school admin sees the
global bank plus their own school's questions, and nothing from another school.
A decision only changes a PROPOSAL row. Nothing reaches `question_slos` from here;
`app.slo_tagging.commit_decided` does that, and nothing in this build calls it.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import SLO, Question, SloTagProposal, User
from app.repository import QuestionRepository
from app.security import require_school_admin
from app.slo_tagging import summary as queue_summary
from app.tenancy import TenantScope

router = APIRouter(prefix="/api/admin/slo-tagging", tags=["slo-tagging"])

LEVEL_NAME = {"K": "knowledge", "U": "understanding", "A": "application"}


class DecideRequest(BaseModel):
    # confirm / override: a row WITH a heuristic proposal.  assign: a row WITHOUT one
    # (the owner classifies it by hand).  skip: either, and it stays untagged.
    decision: Literal["confirm", "override", "assign", "skip"]
    level: Optional[Literal["K", "U", "A"]] = None   # required for override
    note: Optional[str] = Field(default=None, max_length=300)


def _slo_row(s) -> Optional[dict]:
    if s is None:
        return None
    return {"id": s.id, "code": s.code, "text_en": s.text_en, "level": s.cognitive_level}


def _slo_for_level(db: Session, chapter_no: int, level: str) -> Optional[SLO]:
    name = LEVEL_NAME[level]
    return db.execute(select(SLO).where(
        SLO.chapter_no == chapter_no, SLO.cognitive_level == name, SLO.status == "approved",
    ).order_by(SLO.code)).scalars().first()


def _group(p: SloTagProposal) -> str:
    """'proposal' = the heuristic had a cue; 'manual' = it did not, and a person decides."""
    return "proposal" if p.proposed_level else "manual"


def _row(db: Session, p: SloTagProposal, q: Question) -> dict:
    proposed = db.get(SLO, p.proposed_slo_id) if p.proposed_slo_id else None
    final = db.get(SLO, p.final_slo_id) if p.final_slo_id else None
    return {
        "proposal_id": p.id,
        "question_id": q.id, "code": q.code, "item_type": q.item_type,
        "chapter_no": q.chapter_no, "tier": q.tier, "source_type": q.source_type,
        "stem_ur": q.stem_ur, "stem_en": q.stem_en,
        "options": [{"label": o.label, "text": o.text, "is_correct": o.is_correct}
                    for o in sorted(q.options, key=lambda o: o.label)],
        "pool": p.pool,
        "group": _group(p),
        "slo_source": p.slo_source,
        "proposed_level": p.proposed_level,
        "proposed_slo": _slo_row(proposed),
        "confidence": p.confidence,
        "basis": p.basis,
        "state": p.state,
        "final_level": p.final_level,
        "final_slo": _slo_row(final),
        "decided_at": p.decided_at.isoformat() if p.decided_at else None,
        "committed": p.committed_at is not None,
    }


@router.get("/summary")
def summary(scope: TenantScope = Depends(require_school_admin), db: Session = Depends(get_db)):
    """Counts, average confidence, the K/U/A distribution of proposals, and the decision
    progress — the numbers the owner signs off against."""
    s = queue_summary(db)
    visible = select(QuestionRepository.visible_to(scope).subquery().c.id)
    proposals = db.execute(
        select(SloTagProposal).where(SloTagProposal.question_id.in_(visible))
    ).scalars().all()
    by_pool = {"tier_a": 0, "authored": 0}
    for p in proposals:
        by_pool[p.pool] = by_pool.get(p.pool, 0) + 1
    s["visible_proposals"] = by_pool
    # every row in each pool, whatever its state — the tab labels and the "of 50" line
    s["totals"] = {
        pool: db.execute(select(func.count()).select_from(SloTagProposal).where(
            SloTagProposal.pool == pool,
            SloTagProposal.question_id.in_(visible))).scalar()
        for pool in ("tier_a", "authored")
    }
    s["untagged"] = db.execute(select(func.count()).select_from(SloTagProposal).where(
        SloTagProposal.proposed_level.is_(None),
        SloTagProposal.state.in_(("ambiguous", "skipped")),
        SloTagProposal.question_id.in_(visible))).scalar()
    return s


@router.get("/queue")
def queue(
    pool: Optional[Literal["tier_a", "authored", "ambiguous"]] = Query(None),
    scope: TenantScope = Depends(require_school_admin),
    db: Session = Depends(get_db),
):
    """The review queue.

    `tier_a` / `authored` return EVERY row of that pool — proposals first, then the rows the
    heuristic could not decide, which a person must classify. `ambiguous` is the untagged
    list: manual rows that are still undecided or were skipped.
    """
    visible = select(QuestionRepository.visible_to(scope).subquery().c.id)
    stmt = select(SloTagProposal, Question).join(
        Question, Question.id == SloTagProposal.question_id
    ).where(SloTagProposal.question_id.in_(visible))
    if pool == "ambiguous":
        stmt = stmt.where(SloTagProposal.proposed_level.is_(None),
                          SloTagProposal.state.in_(("ambiguous", "skipped")))
    elif pool:
        stmt = stmt.where(SloTagProposal.pool == pool)
    rows = db.execute(stmt.order_by(SloTagProposal.proposed_level.is_(None),
                                    SloTagProposal.id)).all()
    return [_row(db, p, q) for p, q in rows]


@router.post("/proposals/{proposal_id}/decide")
def decide(
    proposal_id: int,
    payload: DecideRequest,
    scope: TenantScope = Depends(require_school_admin),
    db: Session = Depends(get_db),
):
    """Record one decision. Only a PROPOSAL changes here; `question_slos` is untouched.

    * proposal rows: confirm, override (with a level), skip
    * manual rows:   assign (with a level), skip
    A decision can be revised until the tag is committed. Committed rows are frozen.
    """
    from app.slo_tagging import slo_for_question

    p = db.get(SloTagProposal, proposal_id)
    if p is None:
        raise HTTPException(404, "No such proposal.")
    q = db.get(Question, p.question_id)
    visible_ids = {r for (r,) in db.execute(
        select(QuestionRepository.visible_to(scope).subquery().c.id)).all()}
    if q is None or q.id not in visible_ids:
        raise HTTPException(404, "No such proposal.")   # another school's row is not visible
    if p.committed_at is not None:
        raise HTTPException(409, "This tag is already committed; it cannot be re-decided.")

    is_proposal = p.proposed_level is not None
    if payload.decision in ("confirm", "override") and not is_proposal:
        raise HTTPException(409, "The heuristic had no cue for this question. Assign a level by hand.")
    if payload.decision == "assign" and is_proposal:
        raise HTTPException(409, "This row has a heuristic proposal. Confirm, override or skip it.")

    if payload.decision == "confirm":
        p.state, p.final_level, p.final_slo_id = "confirmed", p.proposed_level, p.proposed_slo_id
    elif payload.decision in ("override", "assign"):
        if payload.level is None:
            raise HTTPException(422, f"A {payload.decision} needs a level (K, U or A).")
        slo = slo_for_question(db, q, payload.level)
        if slo is None:
            raise HTTPException(409, f"Chapter {q.chapter_no} has no approved {LEVEL_NAME[payload.level]} SLO.")
        p.state = "overridden" if payload.decision == "override" else "assigned"
        p.final_level, p.final_slo_id = payload.level, slo.id
    else:
        p.state, p.final_level, p.final_slo_id = "skipped", None, None

    p.decided_by = scope.user_id
    p.decided_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(p)
    return _row(db, p, q)
