"""Slice 3 — CSV/XLSX import, provenance badges, and the public licence record.

The stop condition this file defends:

* a teacher can download the template, upload a file, see a mapping preview with
  per-row errors, and only then confirm the import;
* imported rows are tagged `teacher_imported`, belong to the uploading school, and
  carry the "Teacher-imported · <school>" badge;
* another school's teacher cannot see them;
* `/api/licenses` is public, complete, and linked from the PDF.
"""
import io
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
from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import (  # noqa: E402
    OTHER_TEACHER_EMAIL,
    OTHER_TEACHER_PASSWORD,
    TEACHER_EMAIL,
    TEACHER_PASSWORD,
)
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Question  # noqa: E402
from app.provenance import (  # noqa: E402
    AI_GENERATED,
    AUTHORED,
    BOARD_PAST_PAPER,
    CC_BY,
    QUARANTINED,
    TEACHER_IMPORTED,
)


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


# --------------------------------------------------------------------------- template
def test_template_has_one_example_row_per_item_type(client, teacher):
    r = client.get("/api/questions/import/template", headers=teacher)
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    text = r.content.decode("utf-8")
    header, *rows = [line for line in text.splitlines() if line.strip()]
    for required in ("question_text", "option_1", "correct_option", "item_type", "marks"):
        assert required in header
    item_types = [line.split(",")[12] for line in rows]
    assert set(item_types) == {"mcq", "short", "long"}, "one example per item type"
    assert len(rows) == 3


# --------------------------------------------------------------------------- preview
def test_preview_reports_every_row_and_writes_nothing(client, db, teacher):
    before = db.execute(select(Question.id).where(Question.code.like("IMP-%"))).all()

    csv_text = (
        "Question,Class,Subject,Chapter,Type,Marks,Option A,Option B,Option C,Option D,Key,Answer\n"
        # valid MCQ
        "What is the SI unit of force?,9,Physics,3,mcq,1,newton,joule,watt,pascal,A,\n"
        # missing question text
        ",9,Physics,3,mcq,1,a,b,c,d,A,\n"
        # MCQ with no correct option given
        "Which quantity is a vector?,9,Physics,2,mcq,1,force,mass,time,temperature,,\n"
        # item type the app does not know
        "Explain Newton's third law.,9,Physics,3,essay,5,,,,,,Law of action and reaction.\n"
        # class out of range
        "Define speed.,13,Physics,2,short,2,,,,,,Speed is distance over time.\n"
    )
    r = client.post(
        "/api/questions/import/preview",
        headers=teacher,
        files={"file": ("bank.csv", csv_text.encode(), "text/csv")},
    )
    assert r.status_code == 200, r.text
    body = r.json()

    assert body["columns"][0] == "Question"
    assert body["mapping"]["question_text"] == "Question"
    assert body["mapping"]["correct_option"] == "Key"
    assert body["summary"]["total"] == 5
    assert body["summary"]["valid"] == 1
    assert body["summary"]["invalid"] == 4
    assert body["summary"]["can_import"] is False

    # row 1 is the header, so the data rows are numbered 2..6
    by_row = {row["row_no"]: row for row in body["rows"]}
    assert by_row[2]["errors"] == [], "the one good row has no errors"
    assert by_row[3]["errors"] == ["Question text is required."]
    assert any("correct option" in e.lower() for e in by_row[4]["errors"])
    assert any("Unknown item type" in e for e in by_row[5]["errors"])
    assert any("outside 1–12" in e for e in by_row[6]["errors"])

    # the gate: nothing at all was written
    after = db.execute(select(Question.id).where(Question.code.like("IMP-%"))).all()
    assert before == after, "preview must never insert"


def test_preview_can_remap_a_cryptic_header_row(client, teacher):
    """The teacher's mapping overrides the suggestion — nothing is guessed silently."""
    csv_text = (
        "Bayan,Mazmoon,Ch,Item,Bhi,Do,Se,Char,Sahi,Alfaaz\n"
        "Inertia depends on which quantity?,Physics,3,short,1,2,3,4,mass,Newton's first law\n"
    )
    # first pass: no mapping supplied → the app cannot know what "Bayan" means
    r = client.post("/api/questions/import/preview", headers=teacher,
                    files={"file": ("weird.csv", csv_text.encode(), "text/csv")})
    assert r.json()["summary"]["can_import"] is False
    assert "question_text" in r.json()["summary"]["unmapped_required_fields"]

    # second pass: the teacher maps it explicitly
    mapping = {
        "question_text": "Bayan", "subject": "Mazmoon", "chapter": "Ch",
        "item_type": "Item", "class": "Bhi", "marks": "Do",
        "correct_option": "Sahi", "answer": "Alfaaz",
    }
    import json

    r = client.post(
        "/api/questions/import/preview", headers=teacher,
        files={"file": ("weird.csv", csv_text.encode(), "text/csv")},
        data={"mapping": json.dumps(mapping)},
    )
    body = r.json()
    assert body["summary"]["can_import"] is True, body["summary"]
    assert body["rows"][0]["values"]["question_text"].startswith("Inertia")
    assert body["rows"][0]["values"]["class"] == "1"
    assert body["rows"][0]["values"]["chapter"] == "3"


# --------------------------------------------------------------------------- commit
def test_commit_requires_confirmation_then_imports(client, db, teacher):
    csv_text = (
        "question_text,class,subject,chapter,item_type,marks,answer\n"
        # the column layout the template uses, filled by a teacher
    )
    real = (
        "question_text,option_1,option_2,option_3,option_4,correct_option,answer,"
        "class,subject,chapter,difficulty,marks,item_type,board,year,tags\n"
        "Which of these is a scalar quantity?,force,velocity,speed,acceleration,C,,"
        "9,Physics,2,easy,1,mcq,,,vectors\n"
        "State the law of conservation of momentum.,,,,,,Momentum of an isolated system stays constant."
        ",9,Physics,3,medium,2,short,,,momentum\n"
    )
    import json

    mapping = {"question_text": "question_text", "option_1": "option_1",
               "option_2": "option_2", "option_3": "option_3", "option_4": "option_4",
               "correct_option": "correct_option", "answer": "answer", "class": "class",
               "subject": "subject", "chapter": "chapter", "difficulty": "difficulty",
               "marks": "marks", "item_type": "item_type", "board": "board",
               "year": "year", "tags": "tags"}

    # 1. unconfirmed → refused, nothing written
    r = client.post("/api/questions/import/commit", headers=teacher,
                    files={"file": ("bank.csv", real.encode(), "text/csv")},
                    data={"mapping": json.dumps(mapping)})
    assert r.status_code == 400 and "confirm" in r.json()["detail"].lower()
    assert db.execute(select(Question.id).where(Question.code.like("IMP-%"))).first() is None

    # 2. confirmed → both rows land
    r = client.post("/api/questions/import/commit", headers=teacher,
                    files={"file": ("bank.csv", real.encode(), "text/csv")},
                    data={"mapping": json.dumps(mapping), "confirm": "true"})
    assert r.status_code == 200, r.text
    assert r.json()["imported"] == 2
    assert r.json()["source_type"] == "teacher_imported"

    db.expire_all()
    rows = db.execute(
        select(Question).where(Question.code.like("IMP-%")).order_by(Question.code)
    ).scalars().all()
    assert len(rows) == 2
    for q in rows:
        assert q.school_id == 1, "imports belong to the uploading school"
        assert q.source_type == "teacher_imported"
        assert q.status == "approved"
        assert q.tier == "C"
        assert q.license == "School-owned upload"
        assert q.attribution_text.startswith("Imported by")
    mcq = next(q for q in rows if q.item_type == "mcq")
    assert [o.label for o in mcq.options] == ["A", "B", "C", "D"]
    assert [o.text for o in mcq.options if o.is_correct] == ["speed"]
    assert mcq.tags and "vectors" in mcq.tags


def test_import_is_refused_when_a_row_is_still_invalid(client, db, teacher):
    bad = (
        "question_text,class,subject,chapter,item_type,marks,answer\n"
        "Good question here?,9,Physics,1,short,2,Answer text.\n"
        ",9,Physics,1,short,2,\n"
    )
    import json

    mapping = {"question_text": "question_text", "class": "class", "subject": "subject",
               "chapter": "chapter", "item_type": "item_type", "marks": "marks"}
    r = client.post("/api/questions/import/commit", headers=teacher,
                    files={"file": ("bad.csv", bad.encode(), "text/csv")},
                    data={"mapping": json.dumps(mapping), "confirm": "true"})
    assert r.status_code == 400
    assert "still invalid" in r.json()["detail"]["message"]
    assert r.json()["detail"]["invalid_rows"][0]["row_no"] == 3
    # and the valid row was NOT inserted either — all or nothing
    assert db.execute(
        select(Question.id).where(Question.stem_en == "Good question here?")
    ).first() is None


def test_xlsx_upload_is_supported(client, teacher):
    import json

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["question_text", "class", "subject", "chapter", "item_type", "marks", "answer"])
    ws.append(["Why does a body float on water?", 9, "Physics", 7, "short", 2, "Upthrust equals weight."])
    buf = io.BytesIO()
    wb.save(buf)

    r = client.post(
        "/api/questions/import/preview", headers=teacher,
        files={"file": ("sheet.xlsx", buf.getvalue(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r.status_code == 200, r.text
    assert r.json()["summary"]["can_import"] is True
    assert r.json()["columns"][0] == "question_text"


# --------------------------------------------------------------------------- badges
def test_badges_use_the_exact_vocabulary(client, teacher):
    r = client.get("/api/questions?limit=1000", headers=teacher)
    assert r.status_code == 200
    badges = [q["badge"]["label"] for q in r.json()]
    assert badges, "the bank is not empty"
    assert any(b == AUTHORED for b in badges), "authored items wear [Authored]"
    secondary = [s2["label"] for q in r.json() for s2 in q["badge"]["secondary"]]
    assert any(b.startswith(f"{CC_BY} · ") for b in badges + secondary), \
        "a CC-BY dataset item names its licence (as its badge, or as a secondary one)"
    assert all(b["tooltip"] for b in (q["badge"] for q in r.json())), "every badge explains itself"
    # quarantined items are hidden from this teacher only after Tier B is switched off;
    # the vocabulary itself is checked directly here
    for q in r.json():
        assert q["badge"]["label"].split(" · ")[0] in {
            AUTHORED, BOARD_PAST_PAPER, CC_BY, TEACHER_IMPORTED, AI_GENERATED,
            QUARANTINED, "Superseded scheme",
        }


def test_imported_rows_wear_the_school_badge_and_are_usable(client, db, teacher):
    r = client.get("/api/questions?limit=1000", headers=teacher)
    imported = [q for q in r.json() if q["source_type"] == "teacher_imported"]
    assert imported, "the import above must be visible in the bank"
    assert all(q["badge"]["label"] == f"{TEACHER_IMPORTED} · Demo School" for q in imported)

    # usable in the generator: the repository hands them to the draw
    from app.repository import QuestionRepository
    from app.tenancy import TenantScope
    from app.models import User

    user = db.execute(select(User).where(User.email == TEACHER_EMAIL)).scalars().first()
    scope = TenantScope.of(user, school_name="Demo School", allows_tier_b=False)
    pool = QuestionRepository.candidates(
        scope, db, class_level=9, subject="Physics", item_type="mcq"
    )
    assert any(q.source_type == "teacher_imported" for q in pool)


def test_another_school_cannot_see_the_import(client, db):
    other = _login(client, OTHER_TEACHER_EMAIL, OTHER_TEACHER_PASSWORD)
    r = client.get("/api/questions?limit=1000", headers=other)
    assert r.status_code == 200
    assert not [q for q in r.json() if q["source_type"] == "teacher_imported"], \
        "a teacher-imported row is private to the school that uploaded it"


# --------------------------------------------------------------------------- licences
def test_licenses_endpoint_is_public_and_complete(client):
    r = client.get("/api/licenses")          # no Authorization header at all
    assert r.status_code == 200
    body = r.json()
    keys = {s["key"] for s in body["sources"]}
    assert "urdummlu" in keys
    assert "ustad360" in keys, "every third-party source has a licence record"
    urdu = next(s for s in body["sources"] if s["key"] == "urdummlu")
    assert urdu["license"] == "CC-BY-4.0"
    assert urdu["license_url"].startswith("https://creativecommons.org/")
    assert urdu["attribution_text"]
    assert urdu["statement_of_limitation"]
    assert urdu["question_count"] > 0
    assert urdu["licenses_path"] == "/licenses/urdummlu"
    # ---- counts must come from the ROWS, not from the registry's display name -------
    # This block exists because they once did not. `registry()` looked counts up by
    # `src["name"]` — "FBISE — Federal Board past papers" — while the question rows
    # store `upstream_source_name = "FBISE"`. The public licence record therefore
    # reported **0** for a source we hold 50 questions from, and only the two sources
    # whose registry name happened to match exactly were ever right. A public page
    # showing wrong counts is worse than no page, because it looks authoritative.
    by_key = {s["key"]: s for s in body["sources"]}
    assert by_key["fbise"]["question_count"] == 50, by_key["fbise"]
    assert by_key["ustad360"]["question_count"] == 12, by_key["ustad360"]
    # the dataset is the wrapper: every row it brought in, Tier A and Tier B alike.
    # R-59 (owner, 2026-10-10): the 12 Ustad 360 rows are attributed to Ustad 360, not to UrduMMLU,
    # so the UrduMMLU count is the 50 approved rows (it was 62 before the re-tag).
    assert by_key["urdummlu"]["question_count"] == 50, by_key["urdummlu"]
    # ...and the Tier B slice is exactly the quarantined part of it
    assert by_key["ustad360"]["quarantined_count"] == 12, by_key["ustad360"]
    assert by_key["fbise"]["quarantined_count"] == 0, by_key["fbise"]
    # sources we hold nothing from are allowed to be zero — that is a fact, not a bug
    for key in ("mcqtimes", "testpoint", "etest", "examaunty", "gotest", "pakmcqs"):
        assert by_key[key]["question_count"] == 0, (key, by_key[key])
    # exclusions are published too, with the reason
    assert body["excluded_sources"]
    assert any(e["key"] == "pctb" for e in body["excluded_sources"])


def test_single_license_record_and_404(client):
    assert client.get("/api/licenses/urdummlu").status_code == 200
    assert client.get("/api/licenses/not-a-source").status_code == 404


def test_pdf_links_to_the_license_page(client, db, teacher):
    """The stop condition names this explicitly: /licenses is linked from the PDF."""
    from app.models import Paper
    from app.pdf.renderer import render_paper_pdf

    pid = client.post("/api/papers/generate", headers=teacher,
                      json={"pattern_code": "PB-BISE-C9-PHY", "seed": 5}).json()["id"]
    paper = db.get(Paper, pid)
    pdf = render_paper_pdf(paper)
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 100_000

    import fitz  # pymupdf: already a runtime dependency, so no system binary needed

    with fitz.open(stream=pdf, filetype="pdf") as doc:
        text = "\n".join(page.get_text() for page in doc)
    assert "/licenses" in text
    assert "ABOUT THIS PAPER" in text.upper()
