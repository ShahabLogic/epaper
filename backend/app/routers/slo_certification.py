"""Slice 8 — a SchoolAdmin certifies an inferred SLO tag for their own school.

* `GET  /api/questions/{id}/slos`                       any school member: the tags, as this school sees them
* `POST /api/questions/{id}/slos/{code}/certify`        SchoolAdmin: inferred -> school_certified (this school only)
* `POST /api/questions/{id}/slos/{code}/decertify`      SchoolAdmin: reverses it, back to the base provenance

Every write is audited. Only an inferred tag can be certified (board and authored tags are
already vouched for). Only questions this school can see can be touched: a shared question the
school cannot see answers 404, the same as a question that does not exist.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.invitations import audit
from app.models import SLO, Question, SLOCertification, User, question_slos
from app.repository import QuestionRepository
from app.security import require_member, require_school_admin
from app.slo_certification import CERTIFIABLE_FROM, SCHOOL_CERTIFIED, tags_for_questions
from app.tenancy import TenantScope

router = APIRouter(prefix="/api/questions", tags=["questions"])


def _visible_question(scope: TenantScope, db: Session, question_id: int) -> Question:
    q = db.execute(
        QuestionRepository.visible_to(scope).where(Question.id == question_id)
    ).scalar_one_or_none()
    if q is None:
        raise HTTPException(404, "Question not found")
    return q


def _tag_base(db: Session, question_id: int, code: str) -> tuple[SLO, str]:
    slo = db.execute(select(SLO).where(SLO.code == code)).scalar_one_or_none()
    if slo is None:
        raise HTTPException(404, f"Unknown SLO {code}")
    base = db.execute(
        select(question_slos.c.slo_source).where(
            question_slos.c.question_id == question_id, question_slos.c.slo_id == slo.id)
    ).scalar_one_or_none()
    if base is None:
        raise HTTPException(404, f"This question has no tag {code}")
    return slo, base


def _state(db: Session, scope: TenantScope, question_id: int) -> dict:
    """The question's tags as this school sees them, with certification metadata."""
    rows = tags_for_questions(db, [question_id], scope.school_id)[question_id]
    certs = {
        c.slo_id: c for c in db.execute(
            select(SLOCertification).where(
                SLOCertification.school_id == scope.school_id,
                SLOCertification.question_id == question_id,
                SLOCertification.revoked_at.is_(None),
            )
        ).scalars()
    }
    tags = []
    for code, base, eff, sid in rows:
        cert = certs.get(sid)
        who = db.get(User, cert.certified_by_user_id) if cert else None
        tags.append({
            "slo_id": sid, "code": code, "base_source": base, "source": eff,
            "certified": cert is not None,
            "certified_by": (who.full_name or who.email) if who else None,
            "certified_at": cert.certified_at.isoformat() if cert else None,
            "certifiable": base == CERTIFIABLE_FROM and cert is None,
            "decertifiable": cert is not None,
        })
    return {"question_id": question_id, "school_name": scope.school_name, "tags": tags}


@router.get("/{question_id}/slos")
def list_slo_tags(
    question_id: int,
    scope: TenantScope = Depends(require_member),
    db: Session = Depends(get_db),
):
    _visible_question(scope, db, question_id)
    return _state(db, scope, question_id)


@router.post("/{question_id}/slos/{slo_code}/certify")
def certify_slo(
    question_id: int,
    slo_code: str,
    scope: TenantScope = Depends(require_school_admin),
    db: Session = Depends(get_db),
):
    q = _visible_question(scope, db, question_id)
    slo, base = _tag_base(db, question_id, slo_code)
    if base != CERTIFIABLE_FROM:
        raise HTTPException(409, f"Only an inferred tag can be certified. {slo_code} is {base}.")
    now = datetime.now(timezone.utc)
    cert = db.execute(
        select(SLOCertification).where(
            SLOCertification.school_id == scope.school_id,
            SLOCertification.question_id == question_id,
            SLOCertification.slo_id == slo.id,
        )
    ).scalar_one_or_none()
    if cert is not None and cert.revoked_at is None:
        return _state(db, scope, question_id)          # already certified: no-op, no audit row
    actor = db.get(User, scope.user_id)
    if cert is None:
        db.add(SLOCertification(
            school_id=scope.school_id, question_id=question_id, slo_id=slo.id,
            certified_by_user_id=scope.user_id, certified_at=now))
    else:                                              # re-certify after a revoke
        cert.revoked_at = None
        cert.revoked_by_user_id = None
        cert.certified_by_user_id = scope.user_id
        cert.certified_at = now
    audit(db, action="slo.certified", school_id=scope.school_id, actor=actor,
          entity="question", entity_id=q.code,
          detail={"slo_code": slo_code, "slo_id": slo.id, "base_source": base,
                  "as_source": SCHOOL_CERTIFIED})
    db.commit()
    return _state(db, scope, question_id)


@router.post("/{question_id}/slos/{slo_code}/decertify")
def decertify_slo(
    question_id: int,
    slo_code: str,
    scope: TenantScope = Depends(require_school_admin),
    db: Session = Depends(get_db),
):
    q = _visible_question(scope, db, question_id)
    slo, base = _tag_base(db, question_id, slo_code)
    cert = db.execute(
        select(SLOCertification).where(
            SLOCertification.school_id == scope.school_id,
            SLOCertification.question_id == question_id,
            SLOCertification.slo_id == slo.id,
            SLOCertification.revoked_at.is_(None),
        )
    ).scalar_one_or_none()
    if cert is None:
        raise HTTPException(409, f"Your school has not certified {slo_code} on this question.")
    cert.revoked_at = datetime.now(timezone.utc)
    cert.revoked_by_user_id = scope.user_id
    audit(db, action="slo.decertified", school_id=scope.school_id,
          actor=db.get(User, scope.user_id), entity="question", entity_id=q.code,
          detail={"slo_code": slo_code, "slo_id": slo.id, "reverts_to": base})
    db.commit()
    return _state(db, scope, question_id)
