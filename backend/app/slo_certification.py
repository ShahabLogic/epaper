"""Per-school certification of inferred SLO tags (Slice 8).

The rules, in one place:

* Only an INFERRED tag can be certified. Board and authored tags are already vouched for; a
  certification on them would be meaningless and is refused.
* A certification belongs to one school. It changes how that school reads the tag and nothing
  else: not the stored tag, not another school's view, not the proposal queue.
* A school sees `school_certified` for a tag only while its certification is active.
* Revoking returns the school to the base provenance, which is `inferred` by construction.
"""
from __future__ import annotations

from typing import Iterable

from sqlalchemy import select

from app.models import SLO, SLOCertification, question_slos

SCHOOL_CERTIFIED = "school_certified"
CERTIFIABLE_FROM = "inferred"


def effective_source(base_source: str, certified_by_this_school: bool) -> str:
    """What a school sees for one tag. Certification only ever upgrades an inferred tag."""
    if certified_by_this_school and base_source == CERTIFIABLE_FROM:
        return SCHOOL_CERTIFIED
    return base_source


def active_keys(db, school_id: int | None, question_ids: Iterable[int]) -> set[tuple[int, int]]:
    """(question_id, slo_id) pairs this school has certified and not revoked. One query."""
    ids = list(question_ids)
    if school_id is None or not ids:
        return set()
    rows = db.execute(
        select(SLOCertification.question_id, SLOCertification.slo_id).where(
            SLOCertification.school_id == school_id,
            SLOCertification.question_id.in_(ids),
            SLOCertification.revoked_at.is_(None),
        )
    ).all()
    return {(qid, sid) for qid, sid in rows}


def tags_for_questions(db, question_ids: Iterable[int], school_id: int | None):
    """Every tag on the given questions as one school sees it. One query for tags, one for
    certifications.

    Returns {question_id: [(slo_code, base_source, effective_source, slo_id), ...]}.
    """
    ids = list(question_ids)
    out: dict[int, list[tuple[str, str, str, int]]] = {qid: [] for qid in ids}
    if not ids:
        return out
    rows = db.execute(
        select(question_slos.c.question_id, question_slos.c.slo_id, SLO.code,
               question_slos.c.slo_source)
        .join(SLO, SLO.id == question_slos.c.slo_id)
        .where(question_slos.c.question_id.in_(ids))
    ).all()
    certified = active_keys(db, school_id, ids)
    for qid, sid, code, base in rows:
        out[qid].append((code, base, effective_source(base, (qid, sid) in certified), sid))
    for v in out.values():
        v.sort(key=lambda t: t[0])
    return out
