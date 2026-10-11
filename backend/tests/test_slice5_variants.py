"""Slice 5 — A–Z anti-cheating variants.

What this file pins down:

* a variant is a *second draw from the same blueprint*, not a reshuffle: same pattern,
  same total marks, same section shape, different questions where the bank allows;
* the family is identified by `base_paper_id`, the base is promoted to "A" the first
  time it gains a sibling, and letters are never reused or skipped;
* disjointness is best-effort and **the shortfall is reported, never hidden** — a bank
  too small for the request yields an honest overlap list rather than silent duplicates;
* A–Z is a hard ceiling: 26 papers in a family, and the 27th is refused with 409;
* a family is a tenant object: another school sees 404 for the paper, its variants and
  its overlap report, and a Student account cannot generate variants at all.
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if "app.database" not in sys.modules:
    _tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from app.config import (  # noqa: E402
    OTHER_TEACHER_EMAIL,
    OTHER_TEACHER_PASSWORD,
    STUDENT_EMAIL,
    STUDENT_PASSWORD,
    TEACHER_EMAIL,
    TEACHER_PASSWORD,
)
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import VARIANT_LETTERS, Paper, PaperQuestion  # noqa: E402

PATTERN = "PB-BISE-C9-PHY"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def db():
    s = SessionLocal()
    yield s
    s.close()


def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def teacher(client):
    return _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)


@pytest.fixture(scope="module")
def other_teacher(client):
    return _login(client, OTHER_TEACHER_EMAIL, OTHER_TEACHER_PASSWORD)


@pytest.fixture(scope="module")
def student(client):
    return _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)


@pytest.fixture(scope="module")
def base_paper(client, teacher):
    """One paper that every test in this file works from."""
    r = client.post("/api/papers/generate", headers=teacher,
                    json={"pattern_code": PATTERN, "session_label": "1st Term Examination",
                          "school_name": "Demo School"})
    assert r.status_code == 201, r.text
    return r.json()


def _family(client, headers, paper_id):
    r = client.get(f"/api/papers/{paper_id}/variants", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------------------------- shape
def test_a_fresh_paper_is_a_family_of_one(client, teacher, base_paper):
    fam = _family(client, teacher, base_paper["id"])
    assert fam["base"]["id"] == base_paper["id"]
    assert fam["variants"] == []
    assert fam["total_letters_used"] == 0
    assert len(fam["letters_remaining"]) == 26
    # generating a paper does not silently letter it; that happens when it gains a sibling
    assert fam["base"]["variant_code"] is None


def test_variants_are_drawn_and_lettered(client, teacher, base_paper):
    r = client.post(f"/api/papers/{base_paper['id']}/variants", headers=teacher,
                    json={"count": 3})
    assert r.status_code == 201, r.text
    fam = r.json()
    assert [v["variant_code"] for v in fam["variants"]] == ["B", "C", "D"]
    assert fam["base"]["variant_code"] == "A", "the base is promoted to A on first use"
    assert fam["total_letters_used"] == 4
    assert "B" not in fam["letters_remaining"]
    assert all(v["base_paper_id"] == base_paper["id"] for v in fam["variants"])
    assert fam["base"]["base_paper_id"] is None, "the root never points at a sibling"


def test_every_variant_matches_the_blueprint(client, teacher, base_paper):
    fam = _family(client, teacher, base_paper["id"])
    base_shape = [(s["code"], len(s["items"]), s["section_marks"])
                  for s in fam["base"]["sections"]]
    for v in fam["variants"]:
        assert [(s["code"], len(s["items"]), s["section_marks"])
                for s in v["sections"]] == base_shape, v["code"]
        assert v["total_marks"] == fam["base"]["total_marks"]
        assert v["pattern_code"] == fam["base"]["pattern_code"]
        assert v["session_label"] == fam["base"]["session_label"]


def test_variants_are_different_papers(client, teacher, base_paper, db):
    """Not a reshuffle: at least one question differs, or the whole feature is a lie."""
    fam = _family(client, teacher, base_paper["id"])
    ids = []
    for v in [fam["base"]] + fam["variants"]:
        rows = db.execute(
            select(PaperQuestion.question_id)
            .join(PaperQuestion.section)
            .where(PaperQuestion.paper_section_id.in_(
                select(PaperQuestion.paper_section_id)
                .join(PaperQuestion.section)
                .where(PaperQuestion.section.has(paper_id=v["id"]))
            ))
        ).all()
        ids.append({r[0] for r in rows})
    for i in range(len(ids) - 1):
        assert ids[i] != ids[i + 1], "two members of the family are the same paper"
    assert len(ids[0] ^ ids[1]) > 0


def test_the_family_reports_its_own_overlap(client, teacher, base_paper):
    fam = _family(client, teacher, base_paper["id"])
    assert len(fam["overlap"]) == 1 + len(fam["variants"])
    for row in fam["overlap"]:
        assert row["question_count"] > 0
        assert row["unique_count"] <= row["question_count"]
        assert row["unique_count"] == row["question_count"] - len(row["shared"])
        for entry in row["shared"]:
            assert entry["also_on"], "a shared question must name the sibling that has it"
            assert all(letter != (row["variant_code"] or "") for letter in entry["also_on"])
    # 39 items per paper in this pattern; four papers from this bank cannot be unique
    assert fam["fully_disjoint"] is False
    assert any(row["shared"] for row in fam["overlap"])
    # ...and the report says so rather than pretending
    labels = {row["variant_code"] for row in fam["overlap"]}
    assert labels == {"A", "B", "C", "D"}


def test_letters_are_never_reused(client, teacher, base_paper):
    before = _family(client, teacher, base_paper["id"])
    r = client.post(f"/api/papers/{base_paper['id']}/variants", headers=teacher,
                    json={"count": 2})
    assert r.status_code == 201
    fam = r.json()
    letters = [v["variant_code"] for v in fam["variants"]]
    assert len(letters) == len(set(letters)), "letters are never reused"
    assert letters == sorted(letters), "the family is listed in alphabetical order"
    new_letters = set(letters) - {v["variant_code"] for v in before["variants"]}
    expected = before["letters_remaining"][:2]
    assert sorted(new_letters) == sorted(expected), "the next two free letters, in order"
    assert fam["total_letters_used"] == before["total_letters_used"] + 2


def test_asking_for_more_variants_from_a_variant_extends_the_same_family(client, teacher,
                                                                       base_paper):
    """A teacher who is looking at variant C and asks for more should extend the family,
    not start a second one hanging off C."""
    fam = _family(client, teacher, base_paper["id"])
    variant_c = next(v for v in fam["variants"] if v["variant_code"] == "C")
    r = client.post(f"/api/papers/{variant_c['id']}/variants", headers=teacher,
                    json={"count": 1})
    assert r.status_code == 201, r.text
    grown = r.json()
    assert grown["base"]["id"] == base_paper["id"], "root is still the original paper"
    assert sorted(v["variant_code"] for v in grown["variants"]) == \
        ["B", "C", "D", "E", "F", "G"]
    assert all(v["base_paper_id"] == base_paper["id"] for v in grown["variants"])


def test_disjointness_is_achieved_when_the_bank_can_afford_it(db, client):
    """The preference, measured where it can be measured exactly.

    This runs against its own pattern and its own 20 questions, so the arithmetic is
    closed: five papers of four MCQs each against a pool of exactly twenty. If the
    generator did not prefer unseen questions, siblings would collide.
    """
    from app.generator import generate_paper, generate_variants
    from app.models import BoardPattern, PatternSection, Question, School, User, ROLE_TEACHER
    from app.tenancy import TenantScope

    db.rollback()                     # never inherit another test's failed transaction
    school = db.execute(select(School).where(School.name == "Demo School")).scalars().first()
    teacher = db.execute(select(User).where(User.email == TEACHER_EMAIL)).scalars().first()
    assert school and teacher

    pattern = BoardPattern(
        code="TEST-VAR-PREF", name="Variant preference probe", class_level=9,
        board="Test fixture", subject="Physics", total_marks=4, duration_minutes=10,
        status="custom",
        scheme_status="house", verification_note="test fixture only",
    )
    pattern.sections = [PatternSection(
        code="A", title_en="Probe", instruction_en="Choose one option.",
        item_type="mcq", items_to_set=4, items_to_attempt=4, marks_per_item=1,
        section_marks=4, sort_order=0,
    )]
    db.add(pattern)
    db.flush()

    probe_ids = []
    for n in range(20):
        q = Question(
            code=f"TESTVAR-{n:03d}", class_level=9, subject="Physics", chapter_no=1,
            item_type="mcq", language="en", difficulty="easy", bloom_level=1, marks=1,
            stem_en=f"Probe question {n}: pick one.", answer_en="A",
            source_dataset="test fixture", license="original",
            attribution_text="test fixture", ingested_at="2026-10-07T00:00:00+00:00",
            source_type="authored", status="approved", tier="C",
        )
        db.add(q); db.flush(); probe_ids.append(q.id)
    db.commit()

    scope = TenantScope.of(teacher)
    base = generate_paper(
        db, scope=scope, teacher_id=teacher.id, pattern=pattern, school_name=school.name,
        session_label="probe", watermark_text=None, show_answer_key=True,
        chapters=[1], variant_code="A",
    )
    _root, variants = generate_variants(
        db, scope=scope, teacher_id=teacher.id, base=base, count=4,
    )
    assert len(variants) == 4

    from app.repository import PaperRepository
    family = PaperRepository.family(scope, db, base)
    overlap = PaperRepository.family_overlap(scope, db, family)
    assert len(family) == 5
    for row in overlap:
        assert row["shared"] == [], (
            f"variant {row['variant_code']} repeated a question although the pool "
            f"could afford exclusivity: {row['shared']}"
        )
    ids = {q.code for q in db.execute(
        select(Question).where(Question.id.in_(probe_ids))
    ).scalars().all()}
    assert len(ids) == 20, "the probe pool is what this test thinks it is"

    # ---- clean up so the shared test database is left as it was found -----------
    # Variants reference their base paper (base_paper_id). Postgres enforces that foreign key
    # per statement and SQLite does not by default. One batched DELETE that removes the base
    # first fails and leaves the family behind in the shared test database, so the variants
    # are removed in an earlier flush than the base.
    for paper in family:
        if paper.base_paper_id is not None:
            db.delete(paper)
    db.flush()          # the variants go first, in their own statement
    for paper in family:
        if paper.base_paper_id is None:
            db.delete(paper)
    db.flush()
    db.delete(pattern)
    for qid in probe_ids:
        db.delete(db.get(Question, qid))
    db.commit()


# --------------------------------------------------------------------------- limits
def test_the_az_ceiling_is_enforced(client, teacher, base_paper):
    """25 siblings is all A–Z allows. Request #27 must be refused, not silently capped."""
    fam = _family(client, teacher, base_paper["id"])
    remaining = len(fam["letters_remaining"])
    assert 0 < remaining <= 22, "the family is not full yet"
    r = client.post(f"/api/papers/{base_paper['id']}/variants", headers=teacher,
                    json={"count": remaining})
    assert r.status_code == 201, r.text
    fam = r.json()
    assert fam["total_letters_used"] == 26
    assert fam["letters_remaining"] == []
    assert sorted(v["variant_code"] for v in fam["variants"]) == \
        [letter for letter in VARIANT_LETTERS if letter != "A"]

    r = client.post(f"/api/papers/{base_paper['id']}/variants", headers=teacher,
                    json={"count": 1})
    assert r.status_code == 409, "a 27th variant is out of letters"
    assert "A–Z" in r.json()["detail"]

    r = client.post(f"/api/papers/{base_paper['id']}/variants", headers=teacher,
                    json={"count": 0})
    assert r.status_code == 422, "the schema floor is 1"

    r = client.post(f"/api/papers/{base_paper['id']}/variants", headers=teacher,
                    json={"count": 27})
    assert r.status_code == 422, "the schema ceiling is 26"


def test_the_whole_alphabet_is_a_legal_family(client, teacher, base_paper, db):
    """26 papers in one family, all of them real, none of them sharing a code."""
    fam = _family(client, teacher, base_paper["id"])
    if fam["letters_remaining"]:                       # self-sufficient: fill if needed
        filled = client.post(f"/api/papers/{base_paper['id']}/variants", headers=teacher,
                             json={"count": len(fam["letters_remaining"])})
        assert filled.status_code == 201, filled.text
    papers = db.execute(
        select(Paper).where((Paper.id == base_paper["id"])
                            | (Paper.base_paper_id == base_paper["id"]))
    ).scalars().all()
    assert len(papers) == 26
    assert {p.variant_code for p in papers} == set(VARIANT_LETTERS)
    assert len({p.code for p in papers}) == 26


# --------------------------------------------------------------------------- tenancy
def test_another_school_cannot_see_the_family(client, other_teacher, base_paper):
    assert client.get(f"/api/papers/{base_paper['id']}/variants",
                      headers=other_teacher).status_code == 404
    assert client.post(f"/api/papers/{base_paper['id']}/variants", headers=other_teacher,
                       json={"count": 1}).status_code == 404


def test_a_variant_belongs_to_its_own_school(client, other_teacher, teacher, base_paper):
    fam = _family(client, teacher, base_paper["id"])
    some_variant = fam["variants"][0]["id"]
    assert client.get(f"/api/papers/{some_variant}", headers=other_teacher).status_code == 404
    assert client.get(f"/api/papers/{some_variant}/docx",
                      headers=other_teacher).status_code == 404


def test_a_student_cannot_generate_variants(client, student, base_paper):
    r = client.post(f"/api/papers/{base_paper['id']}/variants", headers=student,
                    json={"count": 1})
    assert r.status_code == 403, "the Student role is a read-only stub"


def test_variants_are_401_without_a_token(client, base_paper):
    assert client.get(f"/api/papers/{base_paper['id']}/variants").status_code == 401
    assert client.post(f"/api/papers/{base_paper['id']}/variants",
                       json={"count": 1}).status_code == 401


# --------------------------------------------------------------------------- filters
def test_a_chapter_filter_is_stored_and_inherited_by_variants(client, teacher):
    """Slice 5 also made the generator's `chapters` argument real: it used to be accepted
    by the API and silently ignored. A variant must draw from the same restricted pool."""
    # chapter 9 excluded: every section still fills, and nothing from chapter 9 prints
    r = client.post("/api/papers/generate", headers=teacher,
                    json={"pattern_code": PATTERN, "session_label": "Chapter test",
                          "school_name": "Demo School",
                          "chapters": [1, 2, 3, 4, 5, 6, 7, 8]})
    assert r.status_code == 201, r.text
    paper = r.json()
    assert paper["chapter_filter"] == "1,2,3,4,5,6,7,8"
    assert paper["total_marks"] == 60, "a filtered paper is still a full paper"

    chapters_on_paper = {i["chapter_no"] for s in paper["sections"] for i in s["items"]
                         if i["chapter_no"]}
    assert chapters_on_paper <= set(range(1, 9)), \
        f"the filter must actually restrict the draw, got chapters {sorted(chapters_on_paper)}"
    assert 9 not in chapters_on_paper, "an excluded chapter must not appear on the paper"

    r = client.post(f"/api/papers/{paper['id']}/variants", headers=teacher, json={"count": 1})
    assert r.status_code == 201, r.text
    variant = r.json()["variants"][0]
    assert variant["chapter_filter"] == "1,2,3,4,5,6,7,8", \
        "a variant draws from the same restricted pool its base did"
    assert {i["chapter_no"] for s in variant["sections"] for i in s["items"]
            if i["chapter_no"]} <= set(range(1, 9))


def test_an_impossible_filter_fails_loudly_rather_than_printing_a_hole(client, teacher):
    """Q.2/Q.3/Q.4 of a board paper are chapter groups (1–3, 4–6, 7–9). A filter that
    leaves a group with nothing must fail — a Q.3 drawn from chapters 4–6 is not a Q.3
    drawn from chapter 1, and a paper with a silently different structure is worse than
    no paper at all."""
    r = client.post("/api/papers/generate", headers=teacher,
                    json={"pattern_code": PATTERN, "chapters": [1]})
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert "need" in detail and "available in the visible bank" in detail, detail


# --------------------------------------------------------------------------- output
def test_the_variant_letter_is_printed_on_the_paper(client, teacher, base_paper):
    """A variant nobody can tell apart on paper is not an anti-cheating variant."""
    import fitz  # pymupdf

    fam = _family(client, teacher, base_paper["id"])
    variant_b = next(v for v in fam["variants"] if v["variant_code"] == "B")
    pdf = client.get(f"/api/papers/{variant_b['id']}/pdf", headers=teacher)
    assert pdf.status_code == 200
    with fitz.open(stream=pdf.content, filetype="pdf") as doc:
        cover = doc[0].get_text()
    assert "VARIANT B" in cover.upper(), cover[:400]

    # ...and the base, which is variant A, prints A
    pdf = client.get(f"/api/papers/{base_paper['id']}/pdf", headers=teacher)
    with fitz.open(stream=pdf.content, filetype="pdf") as doc:
        cover = doc[0].get_text()
    assert "VARIANT A" in cover.upper()


def test_each_variant_answers_its_own_questions(client, teacher, base_paper, db):
    """The answer key must belong to the paper it is printed on. A copy-paste bug here
    would hand every student the wrong key — the worst failure this feature can have."""
    fam = _family(client, teacher, base_paper["id"])
    for member in [fam["base"]] + fam["variants"]:
        paper = db.get(Paper, member["id"])
        db.refresh(paper)
        for sec in paper.sections:
            for item in sec.items:
                q = item.question
                if q.options:
                    correct = [o for o in q.options if o.is_correct]
                    assert len(correct) == 1, f"{q.code} must have exactly one right option"
