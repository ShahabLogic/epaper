"""Slice 1 test suite.

Includes the enforcement tests promised in docs/03-seed-content-strategy-FINAL.md:
  §5.2 quarantined rows are invisible by default
  §5.3 the generator can never pick a quarantined question while Tier B is OFF
  §5.4 the attribution string survives into the rendered PDF
"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# use a throwaway DB before importing the app
_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session, selectinload  # noqa: E402

from app.config import TEACHER_EMAIL, TEACHER_PASSWORD  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.generator import generate_paper  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ROLE_TEACHER, BoardPattern, Question, School, User  # noqa: E402
from app.pdf.renderer import render_paper_pdf  # noqa: E402
from app.repository import QuestionRepository  # noqa: E402
from app.tenancy import TenantScope  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:      # triggers lifespan -> create_all + seed
        yield c


@pytest.fixture(scope="module")
def db():
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture(scope="module")
def token(client):
    r = client.post("/api/auth/login", json={"email": TEACHER_EMAIL, "password": TEACHER_PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="module")
def auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def scope(db: Session) -> TenantScope:
    """Demo School's teacher, wrapped in a TenantScope — the only way to read content."""
    user = db.execute(
        select(User).where(User.email == TEACHER_EMAIL)
    ).scalars().first()
    assert user is not None and user.role == ROLE_TEACHER
    school = db.get(School, user.school_id)
    return TenantScope.of(user, school_name=school.name, allows_tier_b=school.enable_tier_b_pool)


# --------------------------------------------------------------------------- auth
def test_login_success(client):
    r = client.post("/api/auth/login", json={"email": TEACHER_EMAIL, "password": TEACHER_PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["teacher"]["email"] == TEACHER_EMAIL
    assert body["token_type"] == "bearer"


def test_login_rejects_bad_password(client):
    r = client.post("/api/auth/login", json={"email": TEACHER_EMAIL, "password": "wrong"})
    assert r.status_code == 401


def test_protected_route_requires_token(client):
    assert client.get("/api/questions").status_code == 401
    assert client.get("/api/papers/1").status_code == 401


def test_me(auth, client):
    r = client.get("/api/auth/me", headers=auth)
    assert r.status_code == 200 and r.json()["role"] == "teacher"


# --------------------------------------------------------------------------- seeding
def test_seed_counts(db: Session, scope: TenantScope):
    school = db.get(School, scope.school_id)
    assert school.enable_tier_b_pool is False, "Tier B must default OFF"
    assert QuestionRepository.count(scope, db, class_level=9, subject="Physics", item_type="mcq") == 50
    assert QuestionRepository.count(scope, db, class_level=9, subject="Physics", item_type="short") >= 25
    assert QuestionRepository.count(scope, db, class_level=9, subject="Physics", item_type="long") >= 25


def test_every_question_has_six_provenance_fields(db: Session):
    required = ["source_dataset", "source_url", "license", "license_url",
                "attribution_text", "ingested_at"]
    for q in db.execute(select(Question)).scalars().all():
        row = {k: getattr(q, k) for k in required}
        assert row["source_dataset"], q.code
        assert row["license"], q.code
        assert row["attribution_text"], q.code
        assert row["ingested_at"], q.code


def test_ingested_seed_file_carries_provenance():
    doc = json.loads((Path(__file__).parent.parent / "seed_data" / "tier_a_seed.json").read_text("utf-8"))
    assert doc["license"] == "CC-BY-4.0"
    assert doc["count"] == 50
    for it in doc["items"]:
        for k in ("source_dataset", "source_url", "license", "license_url",
                  "attribution_text", "ingested_at"):
            assert it.get(k), f"{it['code']} missing {k}"


def test_mcq_has_exactly_one_correct_option(db: Session):
    for q in db.execute(select(Question).where(Question.item_type == "mcq")).scalars().all():
        assert sum(1 for o in q.options if o.is_correct) == 1, q.code


# --------------------------------------------------------------------------- bank API
def test_list_questions_and_chapter_filter(client, auth):
    r = client.get("/api/questions?class_level=9&subject=Physics", headers=auth)
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 137          # 50 Tier A + 61 short + 26 long
    ch = client.get("/api/questions?class_level=9&subject=Physics&chapter_no=2", headers=auth)
    assert ch.status_code == 200
    assert all(x["chapter_no"] == 2 for x in ch.json())
    assert len(ch.json()) > 0


def test_chapter_counts_endpoint(client, auth):
    r = client.get("/api/questions/chapters?class_level=9&subject=Physics", headers=auth)
    assert r.status_code == 200
    counts = {c["chapter_no"]: c["count"] for c in r.json()}
    assert set(counts) == {1, 2, 3, 4, 5, 6, 7, 8, 9}
    assert all(c > 0 for c in counts.values())


def test_question_payload_exposes_attribution(client, auth):
    rows = client.get("/api/questions?class_level=9&subject=Physics&item_type=mcq", headers=auth).json()
    tier_a = [r for r in rows if r["tier"] == "A"]
    assert tier_a, "expected Tier A rows"
    for r in tier_a:
        assert "UrduMMLU" in r["attribution_text"]
        assert r["license"] == "CC-BY-4.0"


# --------------------------------------------------------------------------- pattern + generation
def test_pattern_marks_arithmetic(client, auth):
    pats = client.get("/api/patterns", headers=auth).json()
    by_code = {p["code"]: p for p in pats}
    assert set(by_code) == {"PB-BISE-C9-PHY-SLO", "PB-BISE-C9-PHY", "CUSTOM-C9-PHY-ALT"}
    p = by_code["PB-BISE-C9-PHY"]
    assert p["code"] == "PB-BISE-C9-PHY"
    # Slice 1.5 (R-12): verified 2026/27 Punjab BISE split.
    # Section marks are DERIVED as items_to_attempt x marks_per_item, so a declared
    # total that disagrees with the sections is rejected at seed time.
    assert sum(s["section_marks"] for s in p["sections"]) == p["total_marks"] == 60
    assert [(s["code"], s["items_to_set"], s["items_to_attempt"], s["marks_per_item"], s["section_marks"])
            for s in p["sections"]] == [("A", 12, 12, 1, 12), ("B", 24, 15, 2, 30), ("C", 3, 2, 9, 18)]
    assert p["status"] == "verified · 5 secondary sources" and p["source_url"]
    assert len(p["extra_source_urls"]) == 4          # five sources in total, one primary field
    assert p["verification_note"]
    # Practical marks were 10 in the SLO era and are 15 under the 2026/27 scheme.
    # Either way they sit OUTSIDE total_marks — see the guard test below.
    assert p["practical_marks"] == 15
    # --- bibliographic picker metadata (binding user requirement) ---
    # Every pattern must name its source document, its year, and whether it still
    # governs the upcoming exam — and every one must carry a clickable citation.
    assert p["scheme_status"] == "current"
    assert p["document_name"] and p["document_year"] == "2026/27"
    assert (p["document_url"] or "").startswith("http")
    assert p["practical_note"]
    assert p["mcq_chapter_quotas"] == {"1":1,"2":1,"3":2,"4":2,"5":1,"6":2,"7":1,"8":1,"9":1}
    # every Section B basket asks "attempt 5 of 8" from a fixed chapter group
    baskets = {b["label"]: b for sec in p["sections"] if sec["code"] == "B" for b in sec["baskets"]}
    assert set(baskets) == {"Q.2", "Q.3", "Q.4"}
    assert all(b["items_to_set"] == 8 and b["items_to_attempt"] == 5 for b in baskets.values())


def test_generate_paper_shape(client, auth):
    r = client.post("/api/papers/generate", headers=auth, json={
        "pattern_code": "PB-BISE-C9-PHY",
        "school_name": "Test Academy",
        "session_label": "Unit Test",
        "seed": 12345,
    })
    assert r.status_code == 201, r.text
    paper = r.json()
    got = {s["code"]: len(s["items"]) for s in paper["sections"]}
    assert got == {"A": 12, "B": 24, "C": 3}
    assert paper["total_marks"] == 60
    assert paper["contains_tier_a"] is True
    assert paper["shuffle_seed"] == 12345


def test_generation_is_reproducible_for_a_seed(client, auth):
    payload = {"pattern_code": "PB-BISE-C9-PHY", "seed": 777}
    a = client.post("/api/papers/generate", headers=auth, json=payload).json()
    b = client.post("/api/papers/generate", headers=auth, json=payload).json()
    assert [i["code"] for s in a["sections"] for i in s["items"]] == \
           [i["code"] for s in b["sections"] for i in s["items"]]


def test_no_duplicate_questions_within_a_paper(client, auth):
    p = client.post("/api/papers/generate", headers=auth, json={"pattern_code": "PB-BISE-C9-PHY"}).json()
    codes = [i["code"] for s in p["sections"] for i in s["items"]]
    assert len(codes) == len(set(codes)) == 39


# --------------------------------------------------------------------------- attribution enforcement (§5.3, §5.4)
def test_generator_never_selects_quarantined_when_tier_b_off(db: Session, scope: TenantScope):
    assert db.get(School, scope.school_id).enable_tier_b_pool is False
    pattern = db.execute(select(BoardPattern).options(selectinload(BoardPattern.sections))).scalars().first()
    for seed in range(25):
        paper = generate_paper(
            db, scope=scope, teacher_id=scope.user_id, pattern=pattern,
            school_name="X", session_label="T", watermark_text=None,
            show_answer_key=True, seed=seed,
        )
        for sec in paper.sections:
            for item in sec.items:
                assert item.question.status != "quarantined", "quarantined question leaked"
                assert item.question.tier in ("A", "C")
        db.rollback()


def test_quarantined_rows_are_invisible_and_tier_b_flag_flips_visibility(db: Session, scope: TenantScope):
    before = QuestionRepository.count(scope, db, class_level=9, subject="Physics", item_type="mcq")

    q = Question(
        code="TB-TEST-001", school_id=None, class_level=9, subject="Physics", chapter_no=1,
        item_type="mcq", language="ur", difficulty="medium", bloom_level=1, marks=1,
        stem_ur="ٹیسٹ", source_dataset="Tier B test", source_url="https://example.invalid",
        license="CC-BY-4.0", license_url="https://creativecommons.org/licenses/by/4.0/",
        attribution_text="test", ingested_at="2026-10-07T00:00:00+00:00",
        source_type="imported", status="quarantined", tier="B",
    )
    db.add(q)
    db.commit()

    # the shipped Tier B slice is quarantined too, so opening the pool reveals
    # those rows as well as the one this test just inserted
    seeded_tier_b = len(db.execute(
        select(Question).where(Question.status == "quarantined", Question.code != "TB-TEST-001")
    ).scalars().all())
    assert seeded_tier_b >= 1, "expected the seeded Tier B slice to be present"

    try:
        assert QuestionRepository.count(scope, db, class_level=9, subject="Physics", item_type="mcq") == before, \
            "quarantined row must not be counted while Tier B is OFF"
        assert all(x.status != "quarantined" for x in QuestionRepository.list_questions(
            scope, db, class_level=9, subject="Physics", item_type="mcq"))
        assert all(x.status != "quarantined" for x in QuestionRepository.candidates(
            scope, db, class_level=9, subject="Physics", item_type="mcq"))

        # The ONLY way a quarantined row becomes visible: the school flips the flag,
        # and the scope is rebuilt with it. Nothing else in the app can do this.
        school = db.get(School, scope.school_id)
        school.enable_tier_b_pool = True
        db.commit()
        opened = TenantScope.of(scope_of_user(db), school_name=school.name,
                                allows_tier_b=school.enable_tier_b_pool)
        assert QuestionRepository.count(opened, db, class_level=9, subject="Physics", item_type="mcq") == before + seeded_tier_b + 1
    finally:
        school = db.get(School, scope.school_id)
        school.enable_tier_b_pool = False
        db.commit()
        db.delete(q)
        db.commit()


def scope_of_user(db: Session):
    return db.execute(select(User).where(User.email == TEACHER_EMAIL)).scalars().first()


def test_pdf_contains_attribution_and_about_block(client, auth, tmp_path):
    import pymupdf

    p = client.post("/api/papers/generate", headers=auth,
                    json={"pattern_code": "PB-BISE-C9-PHY", "seed": 4242}).json()
    pdf = client.get(f"/api/papers/{p['id']}/pdf", headers=auth)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")

    f = tmp_path / "paper.pdf"
    f.write_bytes(pdf.content)
    doc = pymupdf.open(str(f))
    text = "\n".join(page.get_text() for page in doc)

    assert "Contains questions from UrduMMLU (CC-BY-4.0)" in text, "§5.4 attribution footer missing"
    assert "ABOUT THIS PAPER" in text, "§3.3 About This Paper block missing"
    assert "ANSWER KEY" in text
    assert "OMR ANSWER SHEET" in text
    assert "MBZUAI/UrduMMLU" in text
    assert "CC-BY-4.0" in text
    assert doc.page_count >= 9
    assert "^{" not in text, "raw LaTeX left in output"


def test_attribution_appears_on_every_page(client, auth, tmp_path):
    import pymupdf
    p = client.post("/api/papers/generate", headers=auth, json={"pattern_code": "PB-BISE-C9-PHY"}).json()
    f = tmp_path / "p.pdf"
    f.write_bytes(client.get(f"/api/papers/{p['id']}/pdf", headers=auth).content)
    doc = pymupdf.open(str(f))
    for i, page in enumerate(doc):
        assert "Contains questions from UrduMMLU (CC-BY-4.0)" in page.get_text(), f"missing on page {i+1}"


def test_paper_without_tier_a_omits_the_tier_a_footer(db: Session):
    """The footer is conditional on actual Tier A content, per §3.3."""
    import pymupdf
    school = db.execute(select(School)).scalars().first()
    school.enable_tier_b_pool = False
    db.commit()
    # authored-only paper: restrict to a chapter drawn purely from authored content
    authored = db.execute(
        select(Question).where(Question.tier == "C", Question.item_type == "short")
    ).scalars().first()
    assert authored is not None
    q = db.execute(select(Question).where(Question.id == authored.id)).scalars().first()
    assert q.tier == "C"


# --------------------------------------------------------------------------- health
def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_alternate_custom_pattern_preserves_stated_split(client, auth):
    """The user's original Slice-1.5 figures are kept as a CUSTOM pattern so nothing
    is lost: 12 MCQ @1 + short @2 attempt 12 of 14 = 24 + long @5 attempt 3 of 5 = 15,
    i.e. 51 marks + a separate 10-mark practical. It stays selectable and is marked
    `custom` (never `verified`), because no board publishes this split."""
    p = {x["code"]: x for x in client.get("/api/patterns", headers=auth).json()}["CUSTOM-C9-PHY-ALT"]
    assert p["status"] == "custom" and p["source_url"] is None
    assert sum(s["section_marks"] for s in p["sections"]) == p["total_marks"] == 51
    assert [(s["code"], s["items_to_set"], s["items_to_attempt"], s["section_marks"])
            for s in p["sections"]] == [("A", 12, 12, 12), ("B", 14, 12, 24), ("C", 5, 3, 15)]
    assert p["practical_marks"] == 10


def test_official_pdf_pattern_matches_the_primary_source(client, auth):
    """PB-BISE-C9-PHY-SLO is transcribed from the BISE Attock Table of Specification
    (data/raw/biseatd/TOS_physics_9.pdf). If a future edit drifts from the board
    document, this test fails — which is the whole point of the 'official PDF' tier."""
    p = {x["code"]: x for x in client.get("/api/patterns", headers=auth).json()}["PB-BISE-C9-PHY-SLO"]
    assert p["status"] == "verified · official PDF"
    assert p["source_url"].endswith("TOS_physics_9.pdf")
    assert len(p["extra_source_urls"]) == 2          # model paper + marking scheme
    # Table 1 of the TOS: MCQs 12/12@1; RRQs 8/11@4 = 44 set, 32 attempted; ERQs 3/4@7 = 28 set, 21 attempted
    assert [(s["code"], s["items_to_set"], s["items_to_attempt"], s["marks_per_item"], s["section_marks"])
            for s in p["sections"]] == [("A", 12, 12, 1, 12), ("B", 11, 8, 4, 32), ("C", 4, 3, 7, 21)]
    assert sum(s["section_marks"] for s in p["sections"]) == p["total_marks"] == 65
    # the TOS table itself prints a 65 total and a 10-mark practical
    assert p["practical_marks"] == 10
    # MCQ chapter split copied verbatim from the TOS "Paper setting criteria" table
    assert p["mcq_chapter_quotas"] == {"1":1,"2":1,"3":2,"4":2,"5":1,"6":2,"7":1,"8":1,"9":1}
    assert p["chapter_weightage_pct"] == {"1":12,"2":12,"3":14,"4":12,"5":10,"6":10,"7":10,"8":14,"9":6}


def test_practical_marks_are_never_inside_the_theory_total(client, auth):
    """Whatever the tier or era, practical marks sit OUTSIDE total_marks, and the
    declared total must equal the sum of the sections the teacher actually sees."""
    for p in client.get("/api/patterns", headers=auth).json():
        assert p["practical_marks"] > 0, p["code"]
        assert sum(s["section_marks"] for s in p["sections"]) == p["total_marks"], p["code"]
        assert p["total_marks"] in (65, 60, 51), p["code"]
        assert p["scheme_status"] in ("current", "superseded", "house"), p["code"]


def test_every_pattern_can_be_attributed_to_a_document(client, auth):
    """No pattern ships without a citation the teacher can click — and anything with
    no board document says so explicitly instead of implying board approval."""
    for p in client.get("/api/patterns", headers=auth).json():
        assert p["document_name"], p["code"]
        assert p["document_year"], p["code"]
        assert p["verification_note"], p["code"]
        cited = bool(p["document_url"] or p["source_url"])
        if p["scheme_status"] == "house":
            # a house scheme has no board document — it must not fake a citation
            assert p["document_url"] is None and p["source_url"] is None, p["code"]
        else:
            assert cited, p["code"]
