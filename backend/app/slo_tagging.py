"""Heuristic cognitive-level proposals for the review queue — Package B, step e.

What this does, and what it does not:

* It PROPOSES a K/U/A level for each Tier A MCQ (inferred) and each authored question
  (authored), using the BISE TOS definitions as cue words, in English and Urdu.
* It writes proposals to `slo_tag_proposals` only. It never writes `question_slos`.
  Committing is a separate, reviewer-initiated step (`commit_decided`).
* When cues are absent or two families fire about equally, it DECLINES and the
  question is recorded as `ambiguous` (untagged). Untagged is not the same as
  wrongly tagged.
* A proposed level names a real SLO in the question's chapter. Where a chapter has two
  SLOs at that level (understanding: 2 per chapter), the proposal takes the one with the
  most lexical overlap with the stem, and on a tie the lowest code. The basis line says
  which rule chose it, so the reviewer can see it.

Run:  python -m app.slo_tagging propose
"""
from __future__ import annotations

import re
import sys
from collections import Counter

#: K = recall/definition, U = explanation/reasoning, A = calculation/application.
#: Cue lists are deliberately short and literal; a cue that is not here is not guessed at.
CUES = {
    "K": {
        "en": ["define", "definition", "state ", "name ", "what is", "what are", "write the",
               "unit of", "is called", "is known as", "give the symbol", "which of the following is"],
        "ur": ["کہلاتا", "کہلاتی", "کہتے ہیں", "یونٹ", "تعریف", "بیان کریں", "نام", "کیا ہے", "کس کو کہتے"],
        "blank": ["____", "……", "...."],
    },
    "U": {
        "en": ["why", "explain", "describe", "how does", "how do", "differentiate", "difference",
               "relationship", "reason", "effect", "justify", "compare", "give reason", "illustrate"],
        "ur": ["کیوں", "وضاحت", "تشریح", "فرق", "کیسے", "تعلق", "اثر", "وجہ"],
        "blank": [],
    },
    "A": {
        "en": ["calculate", "find ", "determine", "compute", "how much", "how many", "solve",
               "work out", "what is the value", "what will be"],
        "ur": ["حساب", "کتنا", "کتنی", "کتنے", "کیا ہو گا", "کیا ہوگا", "کیا ہو گی", "معلوم کریں",
               "نکالیں", "کتنی دیر"],
        "blank": [],
    },
}

_DIGIT = re.compile(r"[0-9۰-۹]")
_NUMBER = re.compile(r"[0-9۰-۹]+(?:\.[0-9]+)?")

#: Strong cues are decisive on their own; weak cues only add evidence. "How many" can be
#: a unit conversion (K-ish) as easily as a calculation, so it must not carry full weight.
STRONG = {
    "define", "definition", "unit of", "is called", "is known as", "name ", "give the symbol",
    "why", "explain", "describe", "differentiate", "justify", "calculate", "determine",
    "compute", "solve", "work out", "find ",
    "کہلاتا", "کہلاتی", "یونٹ", "تعریف", "بیان کریں", "وضاحت", "تشریح", "کیوں", "حساب",
    "معلوم کریں", "نکالیں",
}
_WORD = re.compile(r"[A-Za-z]{4,}")


def _text_of(q) -> str:
    parts = [q.stem_en or "", q.stem_ur or ""]
    return " ".join(p for p in parts if p).strip()


def _has_numeric_options(q) -> bool:
    opts = [o.text or "" for o in (q.options or [])]
    if len(opts) < 3:
        return False
    return sum(1 for o in opts if _DIGIT.search(o)) >= 3


def score(q) -> tuple[dict[str, int], list[str]]:
    """Cue hits per family, plus a human-readable basis."""
    text = _text_of(q)
    low = text.lower()
    hits: Counter = Counter()
    basis: list[str] = []
    strong_a = False
    for level, groups in CUES.items():
        found = set()
        for cue in groups["en"]:
            if cue in low:
                found.add(cue.strip())
        for cue in groups["ur"]:
            if cue in text:
                found.add(cue)
        for cue in groups["blank"]:
            if cue in text:
                found.add("blank")
        for cue in found:
            hits[level] += 2 if (cue in STRONG or cue == "blank") else 1
            if level == "A" and cue in STRONG:
                strong_a = True
        if found:
            basis.append(f"{level}: {', '.join(sorted(found))}")
    numbers = len(_NUMBER.findall(text))
    # Options alone are not evidence: Tier A MCQ options are numeric almost always, so a
    # calculation cue is only strengthened by numbers in the STEM (two or more values).
    if hits["A"] > 0 and (strong_a or numbers >= 2):
        hits["A"] += 2
        basis.append(f"numeric data ({numbers} values in stem)")
    return {k: hits[k] for k in ("K", "U", "A")}, basis


def classify(q) -> dict:
    """{'level': K|U|A|None, 'confidence': float|None, 'basis': str}"""
    hits, basis = score(q)
    ranked = sorted(hits.items(), key=lambda kv: kv[1], reverse=True)
    top_level, top = ranked[0]
    second = ranked[1][1]
    if top == 0 or top == second:
        return {"level": None, "confidence": None,
                "basis": "no decisive cue" if top == 0 else "cues tie: " + "; ".join(basis)}
    margin = top - second
    if top >= 3 and margin >= 2:
        conf = 0.85
    elif top >= 2 and margin >= 1:
        conf = 0.65
    else:
        conf = 0.45
    return {"level": top_level, "confidence": conf, "basis": "; ".join(basis)}


def _slo_for(q, level: str, slos_by_chapter_level: dict) -> tuple[object | None, str]:
    candidates = slos_by_chapter_level.get((q.chapter_no, level), [])
    if not candidates:
        return None, f"no {level} SLO in chapter {q.chapter_no}"
    if len(candidates) == 1:
        return candidates[0], "only SLO at this level in chapter"
    words = {w.lower() for w in _WORD.findall(_text_of(q))}
    best, best_overlap = None, -1
    for s in sorted(candidates, key=lambda s: s.code):
        overlap = len(words & {w.lower() for w in _WORD.findall(s.text_en or "")})
        if overlap > best_overlap:
            best, best_overlap = s, overlap
    if best_overlap > 0:
        return best, f"{len(candidates)} {level} SLOs: best lexical match"
    return best, f"{len(candidates)} {level} SLOs: no lexical match, lowest code"


def slo_for_question(db, q, level: str):
    """The SLO a human assignment lands on — the same rule the proposals use, so an
    assigned tag and a proposed tag for the same level are chosen identically."""
    from sqlalchemy import select

    from app.models import SLO

    name = {"K": "knowledge", "U": "understanding", "A": "application"}[level]
    slos = db.execute(select(SLO).where(
        SLO.chapter_no == q.chapter_no, SLO.cognitive_level == name, SLO.status == "approved",
    )).scalars().all()
    if not slos:
        return None
    slo, _basis = _slo_for(q, level, {(q.chapter_no, level): list(slos)})
    return slo


def propose(db) -> dict:
    """Write proposals for every Tier A MCQ and every authored question not yet proposed.
    Idempotent. Never touches question_slos."""
    from sqlalchemy import select

    from app.models import SLO, Question, SloTagProposal

    already = set(db.execute(select(SloTagProposal.question_id)).scalars().all())
    slos = db.execute(select(SLO).where(SLO.status == "approved")).scalars().all()
    by_cl: dict = {}
    for s in slos:
        by_cl.setdefault((s.chapter_no, _LEVEL_CODE[s.cognitive_level]), []).append(s)

    pools = [
        # Approved Tier A only. Drafts from a bulk ingest wait in review; proposing SLO tags for
        # them would flood the queue before any human has accepted the question.
        ("tier_a", "inferred", select(Question).where(
            Question.tier == "A", Question.item_type == "mcq", Question.status == "approved")),
        ("authored", "authored", select(Question).where(
            Question.source_type == "authored")),
    ]
    made = Counter()
    for pool, source, stmt in pools:
        for q in db.execute(stmt.order_by(Question.id)).scalars().all():
            if q.id in already:
                continue
            result = classify(q)
            if result["level"] is None:
                slo, slo_basis = None, ""
                state = "ambiguous"
            else:
                slo, slo_basis = _slo_for(q, result["level"], by_cl)
                state = "pending" if slo is not None else "ambiguous"
            basis = result["basis"]
            if slo_basis:
                basis = f"{basis} · {slo_basis}".strip(" ·")
            db.add(SloTagProposal(
                question_id=q.id, pool=pool, slo_source=source,
                proposed_level=result["level"] if state == "pending" else None,
                proposed_slo_id=slo.id if state == "pending" else None,
                confidence=result["confidence"] if state == "pending" else None,
                basis=basis or "no decisive cue", state=state,
            ))
            made[(pool, state)] += 1
    db.commit()
    return {f"{p}:{s}": n for (p, s), n in made.items()}


_LEVEL_CODE = {"knowledge": "K", "understanding": "U", "application": "A"}


def summary(db) -> dict:
    """What the review screen shows above the queue."""
    from sqlalchemy import func, select

    from app.models import SloTagProposal

    rows = db.execute(select(
        SloTagProposal.pool, SloTagProposal.state, SloTagProposal.proposed_level,
        func.count(), func.avg(SloTagProposal.confidence),
    ).group_by(SloTagProposal.pool, SloTagProposal.state, SloTagProposal.proposed_level)).all()
    out = {"tier_a": {"proposed": 0, "ambiguous": 0, "avg_confidence": None, "levels": {"K": 0, "U": 0, "A": 0}},
           "authored": {"proposed": 0, "ambiguous": 0, "avg_confidence": None, "levels": {"K": 0, "U": 0, "A": 0}}}
    conf_sum = {"tier_a": [0.0, 0], "authored": [0.0, 0]}
    for pool, state, level, n, avg in rows:
        bucket = out[pool]
        if state == "ambiguous":
            bucket["ambiguous"] += n
            continue
        bucket["proposed"] += n
        if level in bucket["levels"]:
            bucket["levels"][level] += n
        if avg is not None:
            conf_sum[pool][0] += float(avg) * n
            conf_sum[pool][1] += n
    for pool in out:
        s, n = conf_sum[pool]
        out[pool]["avg_confidence"] = round(s / n, 2) if n else None
    out["decided"] = db.execute(select(func.count()).select_from(SloTagProposal).where(
        SloTagProposal.state.in_(("confirmed", "overridden", "assigned", "skipped")))).scalar()
    for pool in ("tier_a", "authored"):
        tagged = db.execute(select(SloTagProposal.confidence).where(
            SloTagProposal.pool == pool,
            SloTagProposal.state.in_(("confirmed", "overridden", "assigned")))).scalars().all()
        out[pool]["tagged"] = len(tagged)
        scored = [c for c in tagged if c is not None]
        out[pool]["avg_confidence_tagged"] = round(sum(scored) / len(scored), 2) if scored else None
    out["tier_a"]["undecided"] = db.execute(select(func.count()).select_from(SloTagProposal).where(
        SloTagProposal.pool == "tier_a", SloTagProposal.state.in_(("pending", "ambiguous")))).scalar()
    out["total"] = db.execute(select(func.count()).select_from(SloTagProposal)).scalar()
    return out


def commit_decided(db, *, actor_id: int) -> dict:
    """Write CONFIRMED and OVERRIDDEN proposals into question_slos, with their provenance.

    Not called by anything in this build. Tags are not committed until the owner has signed
    off on the review screen. Refuses while ANY Tier A row is undecided, so a half-walked
    queue cannot leak in. Skipped rows are never written: they stay untagged.
    """
    from datetime import datetime, timezone

    from sqlalchemy import insert, select

    from app.models import SLO, SloTagProposal, question_slos

    undecided = db.execute(select(SloTagProposal.id).where(
        SloTagProposal.pool == "tier_a",
        SloTagProposal.state.in_(("pending", "ambiguous")))).scalars().all()
    if undecided:
        raise RuntimeError(f"{len(undecided)} Tier A row(s) still undecided — commit refused.")
    now = datetime.now(timezone.utc)
    written = 0
    for p in db.execute(select(SloTagProposal).where(
            SloTagProposal.state.in_(("confirmed", "overridden", "assigned")),
            SloTagProposal.committed_at.is_(None))).scalars().all():
        slo_id = p.final_slo_id or p.proposed_slo_id
        if slo_id is None:
            continue
        exists = db.execute(select(question_slos.c.question_id).where(
            question_slos.c.question_id == p.question_id,
            question_slos.c.slo_id == slo_id)).first()
        if not exists:
            db.execute(insert(question_slos).values(
                question_id=p.question_id, slo_id=slo_id, slo_source=p.slo_source))
            written += 1
        p.committed_at = now
    db.commit()
    return {"written": written}


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] != "propose":
        print(__doc__)
        sys.exit(0)
    from app.database import SessionLocal
    with SessionLocal() as db:
        print(propose(db))
