"""Package B — cognitive (K/U/A) matching, tag provenance, and the graduated disclosure.

The algorithm is tested on plain objects (no database), so the assertions are about
the rules themselves. The API tests at the bottom check the same rules end to end
against the running application, and are written so they hold whether or not a
reviewer has committed any tags yet.
"""
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cognitive import (  # noqa: E402
    CAVEAT_LEAD,
    SECTION_NOTE,
    MatchPolicy,
    build_report,
    disclosure,
    match_section,
)
from app.slo_tagging import classify  # noqa: E402


def _q(qid, chapter, code=None):
    return SimpleNamespace(id=qid, chapter_no=chapter, code=code or f"Q{qid}",
                           stem_en="", stem_ur="", options=[], item_type="mcq")


def _pool(per_chapter: dict[str, int], source: str, start: int = 1):
    """Build a pool over chapters 1–9 with `per_chapter` = {"K": n, "U": n, "A": n} tags."""
    qs, tags, nid = [], {}, start
    for ch in range(1, 10):
        for level, n in per_chapter.items():
            for _ in range(n):
                q = _q(nid, ch)
                qs.append(q)
                tags[nid] = [(f"SLO-{ch}-{level}", level, source)]
                nid += 1
    return qs, tags


def _initial_blocks(pool, quotas, rng):
    """Mimic the chapter-quota draw that runs before matching."""
    by_ch = {}
    for q in pool:
        by_ch.setdefault(q.chapter_no, []).append(q)
    items = []
    for ch, n in sorted(quotas.items()):
        items.extend(rng.sample(by_ch[ch], n))
    return [{"label": "A", "items": items}]


MCQ_QUOTAS = {1: 1, 2: 1, 3: 2, 4: 2, 5: 1, 6: 2, 7: 1, 8: 1, 9: 1}   # the board's, sums to 12
SPEC_A = {"K": 3, "U": 7, "A": 2}                                       # the TOS, sums to 12


def test_slo_quotas_are_respected():
    """Feasible pool: the section lands exactly on K3/U7/A2, and every chapter keeps its
    board quota. Matching may only change WHICH question fills a slot, never where."""
    rng = random.Random(11)
    pool, tags = _pool({"K": 2, "U": 3, "A": 2}, source="authored")
    blocks = _initial_blocks(pool, MCQ_QUOTAS, rng)
    before = {ch: sum(1 for q in blocks[0]["items"] if q.chapter_no == ch) for ch in MCQ_QUOTAS}

    rep = match_section(blocks, section_code="A", spec=SPEC_A, pool=pool, tags=tags,
                        policy=MatchPolicy("inclusive"), rng=rng)

    assert rep["delivered"] == SPEC_A
    assert rep["matched"] == 12 and rep["fell_back"] == 0
    assert rep["line"] == "Section A: requested K=3/U=7/A=2, delivered K=3/U=7/A=2 — OK"
    after = {ch: sum(1 for q in blocks[0]["items"] if q.chapter_no == ch) for ch in MCQ_QUOTAS}
    assert after == before == MCQ_QUOTAS
    ids = [q.id for q in blocks[0]["items"]]
    assert len(ids) == len(set(ids)) == 12, "no question may appear twice"
    assert rep["sources"] == {"board": 0, "authored": 12, "school_certified": 0, "inferred": 0}


def test_slo_fallback_logs_warning():
    """Application-poor pool: only one application-level question exists anywhere. The
    section must deliver one A, fall back for the second, and say so in the report —
    never fill it silently."""
    rng = random.Random(3)
    pool, tags = _pool({"K": 2, "U": 3, "A": 0}, source="authored")
    pool.append(_q(999, 4, "LONE-A"))
    tags[999] = [("SLO-4-A", "A", "authored")]
    blocks = _initial_blocks(pool, MCQ_QUOTAS, rng)

    rep = match_section(blocks, section_code="A", spec=SPEC_A, pool=pool, tags=tags,
                        policy=MatchPolicy("inclusive"), rng=rng)

    assert rep["delivered"]["A"] == 1, "as many as it can at the requested level"
    assert rep["fell_back"] == 12 - rep["matched"] and rep["fell_back"] >= 1
    assert rep["line"].endswith("item" + ("s" if rep["fell_back"] != 1 else "") + " fell back to any-level")
    report = build_report([rep], MatchPolicy("inclusive"))
    assert report["warnings"] == [rep["line"]], "the shortfall must reach the paper's report"
    assert len(rep["fallback_codes"]) == rep["fell_back"]


def test_strict_mode_does_not_count_inferred_tags():
    """Strict = board + authored only. An inferred-only pool gives a shortfall under strict
    and a full match under inclusive — the two modes must disagree, or the switch is a lie."""
    rng = random.Random(5)
    pool, tags = _pool({"K": 2, "U": 3, "A": 2}, source="inferred")
    blocks = _initial_blocks(pool, MCQ_QUOTAS, rng)
    strict = match_section(blocks, section_code="A", spec=SPEC_A, pool=pool, tags=tags,
                           policy=MatchPolicy("strict"), rng=random.Random(5))
    assert strict["matched"] == 0 and strict["fell_back"] == 12

    blocks = _initial_blocks(pool, MCQ_QUOTAS, random.Random(5))
    inclusive = match_section(blocks, section_code="A", spec=SPEC_A, pool=pool, tags=tags,
                              policy=MatchPolicy("inclusive"), rng=random.Random(5))
    assert inclusive["matched"] == 12
    assert inclusive["sources"]["inferred"] == 12


def _section(code, matched, inferred, delivered=None):
    return {"code": code, "matched": matched, "fell_back": 0,
            "sources": {"board": 0, "authored": matched - inferred, "inferred": inferred},
            "line": "", "requested": {}, "delivered": delivered or {}}


@pytest.mark.parametrize("inferred,expect_quiet,expect_count,expect_lead", [
    (0, False, False, False),     # 0%: no inference line at all
    (5, True, False, False),      # ~42%: quiet line
    (12, False, True, True),      # 100%: caveat leads, N-of-M line follows
])
def test_paper_disclosure_includes_inferred_count(inferred, expect_quiet, expect_count, expect_lead):
    report = build_report([_section("A", 12, inferred)], MatchPolicy("inclusive"))
    d = disclosure(report)
    text = " ".join(d["lines"])
    assert d["lines"][0] == "Cognitive quotas per BISE TOS; see report for any shortfall."
    assert ("Some items carry inferred cognitive tags — see report." in text) is expect_quiet
    assert (f"{inferred} of 12 items classified using inferred tags; the source does not certify "
            "their level." in text) is expect_count
    assert (d["lead"] == CAVEAT_LEAD) is expect_lead
    notes = d["section_notes"]
    if inferred == 12:
        assert notes == {"A": SECTION_NOTE}, "a 100%-inferred section carries the inline note"
    else:
        assert notes == {}, "partial inference is disclosed in the About block, not inline"


def test_disclosure_is_silent_when_matching_was_off():
    assert disclosure(None) == {"lead": None, "lines": [], "section_notes": {}, "all_inferred": False}
    assert disclosure({"applied": False, "reason": "x"})["lines"] == []


# ---- tagging: the classifier never guesses ---------------------------------------

def _authored(stem):
    return SimpleNamespace(stem_en=stem, stem_ur=None, options=[], item_type="short")


def test_classifier_proposes_on_clear_cues_and_declines_on_ties():
    assert classify(_authored("Define density and write its SI unit."))["level"] == "K"
    assert classify(_authored("Why are cooking pans made of metal?"))["level"] == "U"
    assert classify(_authored("Calculate the acceleration of a car that starts from rest "
                              "and reaches 20 m/s in 5 s."))["level"] == "A"
    tie = classify(_authored("What is meant by the greenhouse effect?"))
    assert tie["level"] is None and tie["confidence"] is None, "a tie stays untagged"


def test_proposing_never_writes_question_slos(client, proposals):
    """Owner's rule: proposals land in the review queue; the bank's tags do not change."""
    from app.database import SessionLocal
    from app.models import question_slos
    from app.slo_tagging import propose
    from sqlalchemy import func, select

    with SessionLocal() as db:
        before = db.execute(select(func.count()).select_from(question_slos)).scalar()
        propose(db)            # idempotent: rows already proposed are skipped
        after = db.execute(select(func.count()).select_from(question_slos)).scalar()
    assert before == after


# ---- end to end through the API (in-process, same rules) ---------------------------

@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def proposals(client):
    """The review queue needs proposals in whichever database this session is bound to.
    `client` runs the lifespan (tables + seed); proposing is idempotent, so this is safe to
    run here, and it means the tests do not depend on a previous run having populated it."""
    from app.database import SessionLocal
    from app.slo_tagging import propose
    with SessionLocal() as db:
        propose(db)
    yield


@pytest.fixture(scope="module")
def teacher_headers(client):
    from app.config import TEACHER_EMAIL, TEACHER_PASSWORD
    r = client.post("/api/auth/login", json={"email": TEACHER_EMAIL, "password": TEACHER_PASSWORD})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_api_generation_matches_the_tos_and_reports_every_section(client, teacher_headers):
    r = client.post("/api/papers/generate", headers=teacher_headers, json={
        "pattern_code": "PB-BISE-C9-PHY-SLO", "match_cognitive": True,
        "cognitive_mode": "inclusive", "seed": 1234})
    assert r.status_code == 201, r.text
    p = r.json()
    rep = p["cognitive_report"]
    assert rep["applied"] is True and rep["mode"] == "inclusive"
    spec = {"A": {"K": 3, "U": 7, "A": 2}, "B": {"K": 3, "U": 6, "A": 2}, "C": {"K": 1, "U": 2, "A": 1}}
    assert {s["code"] for s in rep["sections"]} == {"A", "B", "C"}
    for s in rep["sections"]:
        assert s["requested"] == spec[s["code"]]
        assert sum(s["requested"].values()) == s["total"]
        assert s["matched"] + s["fell_back"] == s["total"]
    # every fallback is named in the warnings; no silent shortfall
    assert rep["warnings"] == [s["line"] for s in rep["sections"] if s["fell_back"]]
    # chapter quotas survive matching
    counts = {ch: sum(1 for it in p["sections"][0]["items"] if it["chapter_no"] == ch) for ch in range(1, 10)}
    assert counts == {1: 1, 2: 1, 3: 2, 4: 2, 5: 1, 6: 2, 7: 1, 8: 1, 9: 1}


def test_api_refuses_matching_for_a_pattern_without_a_cognitive_spec(client, teacher_headers):
    r = client.post("/api/papers/generate", headers=teacher_headers,
                    json={"pattern_code": "PB-BISE-C9-PHY", "match_cognitive": True})
    assert r.status_code == 422
    assert "no published cognitive spec" in r.json()["detail"]


def test_api_chapter_restriction_says_quotas_were_not_applied(client, teacher_headers):
    r = client.post("/api/papers/generate", headers=teacher_headers, json={
        "pattern_code": "PB-BISE-C9-PHY-SLO", "match_cognitive": True, "chapters": [1, 2]})
    assert r.status_code == 201, r.text
    rep = r.json()["cognitive_report"]
    assert rep["applied"] is False
    assert "not applied" in rep["reason"]


def test_matching_finds_a_feasible_swap_a_greedy_pass_would_miss():
    """Chapter 4 has two slots, both already holding K-level questions, and the only spare
    A-level question in the whole pool sits in chapter 4. A greedy pass that only replaces
    'unsatisfied' items would deliver zero A. The flow-based pass must find the swap."""
    ch4_k1 = _q(1, 4, "K1")
    ch4_k2 = _q(2, 4, "K2")
    spare_a = _q(3, 4, "A-SPARE")
    other = [_q(10 + i, ch, f"O{i}") for i, ch in enumerate([1, 2, 3, 5, 6, 7, 8, 9])]
    tags = {1: [("S4K", "K", "authored")], 2: [("S4K", "K", "authored")],
            3: [("S4A", "A", "authored")]}
    for o in other:
        tags[o.id] = [("SX", "U", "authored")]
    blocks = [{"label": "A", "items": [ch4_k1, ch4_k2] + other}]
    rep = match_section(blocks, section_code="A", spec={"K": 0, "U": 0, "A": 1},
                        pool=[ch4_k1, ch4_k2, spare_a] + other, tags=tags,
                        policy=MatchPolicy("inclusive"), rng=random.Random(0))
    assert rep["delivered"]["A"] == 1 and rep["fell_back"] == 9
    assert spare_a in blocks[0]["items"], "the A-level question must be on the paper"
    assert sum(1 for q in blocks[0]["items"] if q.chapter_no == 4) == 2, "chapter quota kept"


def test_multi_part_sections_are_reported_not_faked():
    """A section split into sub-questions is not swapped (each sub-question has its own chapter
    counts). The report must say so; it must not claim a match."""
    a, b = _q(1, 1), _q(2, 2)
    blocks = [{"label": "Q.2", "items": [a]}, {"label": "Q.3", "items": [b]}]
    rep = match_section(blocks, section_code="B", spec={"K": 1, "U": 0, "A": 0},
                        pool=[a, b], tags={}, policy=MatchPolicy("inclusive"), rng=random.Random(0))
    assert rep["skipped"] is True and rep["matched"] == 0
    assert "not applied" in rep["line"]
    report = build_report([rep], MatchPolicy("inclusive"))
    assert report["warnings"] == [rep["line"]]


# ---- the review queue: who may see it, what it refuses -------------------------------

def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_review_queue_is_school_admin_only(client, teacher_headers, proposals):
    from app.config import SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD
    assert client.get("/api/admin/slo-tagging/queue?pool=tier_a", headers=teacher_headers).status_code == 403
    admin = _login(client, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)
    r = client.get("/api/admin/slo-tagging/queue?pool=tier_a", headers=admin)
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 50, "every Tier A MCQ is in the queue — the owner walks all 50"
    assert {row["group"] for row in rows} == {"proposal", "manual"}
    assert all(row["slo_source"] == "inferred" for row in rows if row["pool"] == "tier_a"), (
        "Tier A tags are inferred, always — including the ones a person assigns")


def test_decisions_match_the_row_kind(client, proposals):
    """A row with a heuristic proposal is confirmed/overridden/skipped; a row without one is
    assigned by hand or skipped. Crossing the two is refused, so a guess cannot be confirmed
    and a cue-less row cannot be quietly tagged by a button meant for a proposal."""
    from app.config import SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD
    admin = _login(client, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)
    rows = client.get("/api/admin/slo-tagging/queue?pool=tier_a", headers=admin).json()
    manual = next(r for r in rows if r["group"] == "manual")
    proposal = next(r for r in rows if r["group"] == "proposal")
    url = "/api/admin/slo-tagging/proposals/{}/decide"
    assert client.post(url.format(manual["proposal_id"]), headers=admin,
                       json={"decision": "confirm"}).status_code == 409
    assert client.post(url.format(manual["proposal_id"]), headers=admin,
                       json={"decision": "override", "level": "K"}).status_code == 409
    assert client.post(url.format(proposal["proposal_id"]), headers=admin,
                       json={"decision": "assign", "level": "K"}).status_code == 409


def test_commit_refuses_while_any_tier_a_row_is_undecided(client, proposals):
    """The commit path exists but is not run in this build. It must refuse a half-reviewed
    queue, so nothing can leak into the bank by accident."""
    from app.database import SessionLocal
    from app.slo_tagging import commit_decided
    from sqlalchemy import func, select
    from app.models import SloTagProposal, question_slos

    with SessionLocal() as db:
        undecided = db.execute(select(func.count()).select_from(SloTagProposal).where(
            SloTagProposal.pool == "tier_a",
            SloTagProposal.state.in_(("pending", "ambiguous")))).scalar()
        if not undecided:
            pytest.skip("every Tier A row has been decided; the guard is exercised by the commit itself")
        before = db.execute(select(func.count()).select_from(question_slos)).scalar()
        with pytest.raises(RuntimeError, match="undecided"):
            commit_decided(db, actor_id=0)
        assert db.execute(select(func.count()).select_from(question_slos)).scalar() == before


def test_every_export_format_reads_the_same_disclosure():
    """PDF, DOCX and QTI all print `Obligations.about_paragraphs`. The cognitive words must
    come from there, once, so the three formats cannot disagree about inference."""
    from app.export.obligations import Obligations
    report = build_report([_section("A", 12, 12)], MatchPolicy("inclusive"))
    ob = Obligations(cognitive=disclosure(report))
    paras = ob.about_paragraphs
    assert paras[0] == CAVEAT_LEAD, "a fully inferred paper leads with the caveat"
    assert "12 of 12 items classified using inferred tags; the source does not certify their level." in paras
    assert ob.cognitive["section_notes"] == {"A": SECTION_NOTE}
    clean = Obligations()
    assert not any("inferred" in p for p in clean.about_paragraphs), "no inference, no inference text"
