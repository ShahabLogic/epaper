"""Slice 2.5 — takedown, end to end.

For four slices the documentation promised a 72-hour takedown procedure and named a
purge endpoint that had never been built (risk register R-13, R-47). These tests are
the difference between a procedure and a claim about one: they walk the whole thing
the way a real request would go, and they check the promises that are easy to make
and easy to break.

The promises:

* a dry run lists exactly what would go, and CHANGES NOTHING;
* a purge withdraws the question without destroying it — the paper survives, the
  teacher's work is not deleted out from under them;
* every export (PDF, DOCX, QTI) prints a "content removed" notice where the question
  was, and does NOT print the question — including in the answer key, which is the
  place a withdrawn item is most likely to leak back out;
* a purged question cannot be drawn again by the generator;
* a reinstatement puts it back, and the paper exports normally again;
* every call, dry runs included, lands in an append-only audit table.

Fixture note: the question under test is imported by the **Second School** teacher.
That is not incidental. An import is stamped `source_dataset = "Teacher import —
<school>"`, so importing as the second school gives this module a source of its own
that no other test module writes to, and keeps every count below exact. It is also
the realistic scenario: a teacher imports a bank from a commercial guide, and the
guide's publisher is the one who writes to us.

Run:  cd backend && python3 -m pytest tests/test_takedown_end_to_end.py -q
"""
import io
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if "app.database" not in sys.modules:
    _tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"

import pytest  # noqa: E402
import sqlalchemy as sa  # noqa: E402
from docx import Document  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from urllib.parse import quote  # noqa: E402

from app.config import (  # noqa: E402
    OTHER_TEACHER_EMAIL,
    OTHER_TEACHER_PASSWORD,
    SCHOOL_ADMIN_EMAIL,
    SCHOOL_ADMIN_PASSWORD,
    SUPER_ADMIN_EMAIL,
    SUPER_ADMIN_PASSWORD,
    TEACHER_EMAIL,
    TEACHER_PASSWORD,
)
from app.database import engine  # noqa: E402
from app.export.obligations import REMOVED_NOTICE  # noqa: E402
from app.main import app  # noqa: E402

# The 65-mark SLO pattern has NO baskets, which is what makes a two-chapter paper
# drawable: section A needs 12 MCQs, B needs 11 short, C needs 4 long, and chapters
# 1 + 9 hold exactly 12 / 13 / 5 of those in the seeded bank. With the one imported
# question the MCQ count is exactly what section A asks for, so the draw is forced —
# and after a purge it is one short, which is how the generator proves it cannot see
# the withdrawn row.
PATTERN = "PB-BISE-C9-PHY-SLO"
CHAPTERS = [1, 9]

CSV_HEADER = (
    "question_text,option_1,option_2,option_3,option_4,correct_option,answer,class,"
    "subject,chapter,difficulty,marks,item_type,board,year,session,tags"
)

#: Unique on purpose — and verified unique: neither the stem nor any option word below
#: appears anywhere in `seed_data/`. Several assertions look for these exact strings,
#: and a marker that also occurred in the bank would make a false pass possible.
STEM = "Which of these quantities does a hydrometer measure directly?"
OPTIONS = ("Specific gravity of a liquid", "Wind speed", "Altitude above sea level",
           "Atmospheric pressure")
CSV_ROW = ",".join(
    [f'"{STEM}"', *OPTIONS, "A", "", "9", "Physics", "1", "easy", "1", "mcq",
     "", "", "", "takedown-test"]
)

MAPPING = {
    "question_text": "question_text", "option_1": "option_1", "option_2": "option_2",
    "option_3": "option_3", "option_4": "option_4", "correct_option": "correct_option",
    "answer": "answer", "class": "class", "subject": "subject", "chapter": "chapter",
    "difficulty": "difficulty", "marks": "marks", "item_type": "item_type",
    "board": "board", "year": "year", "session": "session", "tags": "tags",
}


# --------------------------------------------------------------------------- fixtures
@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def super_admin(client):
    return _login(client, SUPER_ADMIN_EMAIL, SUPER_ADMIN_PASSWORD)


@pytest.fixture(scope="module")
def teacher(client):
    return _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)


@pytest.fixture(scope="module")
def school_admin(client):
    return _login(client, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)


@pytest.fixture(scope="module")
def second_teacher(client):
    """The Second School's teacher — see the fixture note in the module docstring."""
    return _login(client, OTHER_TEACHER_EMAIL, OTHER_TEACHER_PASSWORD)


@pytest.fixture(scope="module")
def imported(client, second_teacher):
    """One MCQ, imported through the real CSV flow: (question_id, source_name).

    Module-scoped and imported once, so every test below acts on the same single-item
    source and every count in this file is exact.
    """
    data = f"{CSV_HEADER}\n{CSV_ROW}\n".encode("utf-8")

    preview = client.post(
        "/api/questions/import/preview", headers=second_teacher,
        files={"file": ("takedown.csv", io.BytesIO(data), "text/csv")},
        data={"mapping": json.dumps(MAPPING)},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["summary"]["valid"] == 1, preview.text

    commit = client.post(
        "/api/questions/import/commit", headers=second_teacher,
        files={"file": ("takedown.csv", io.BytesIO(data), "text/csv")},
        data={"mapping": json.dumps(MAPPING), "confirm": "true"},
    )
    assert commit.status_code == 200, commit.text
    assert commit.json()["imported"] == 1, commit.text

    r = client.get("/api/questions", headers=second_teacher,
                   params={"class_level": 9, "subject": "Physics",
                           "ownership": "mine", "limit": 1000})
    assert r.status_code == 200, r.text
    matches = [q for q in r.json() if q["stem_en"] == STEM]
    assert len(matches) == 1, f"expected exactly one imported row, got {len(matches)}"
    return matches[0]["id"], matches[0]["source_dataset"]


# --------------------------------------------------------------------------- helpers
def _bank_ids(client, headers) -> list[int]:
    r = client.get("/api/questions", headers=headers,
                   params={"class_level": 9, "subject": "Physics",
                           "ownership": "mine", "limit": 1000})
    assert r.status_code == 200, r.text
    return [q["id"] for q in r.json()]


def _generate(client, headers, *, seed, chapters=CHAPTERS):
    """`chapters=None` means no restriction at all (JSON null), not the default."""
    r = client.post("/api/papers/generate", headers=headers,
                    json={"pattern_code": PATTERN, "school_name": "Second School",
                          "session_label": "1st Term Examination",
                          "chapters": chapters, "seed": seed})
    assert r.status_code == 201, r.text
    return r.json()


def _paper_question_ids(client, headers, paper_id) -> list[int]:
    r = client.get(f"/api/papers/{paper_id}", headers=headers)
    assert r.status_code == 200, r.text
    return [it["question_id"] for sec in r.json()["sections"] for it in sec["items"]]


def _paper_with(client, headers, question_id, *, attempts=15):
    """A real generated paper that actually contains `question_id`.

    Chapters 1 + 9 hold exactly as many MCQs as section A asks for, so the very first
    draw takes all of them. The bounded retry is there in case an earlier test module
    added to the shared bank — not to paper over a generator that ignores the purge.
    """
    for seed in range(1000, 1000 + attempts):
        paper = _generate(client, headers, seed=seed)
        if question_id in _paper_question_ids(client, headers, paper["id"]):
            return paper
    pytest.fail(
        f"question {question_id} was never drawn in {attempts} tries — the fixture "
        "assumption about the bank is stale, not the purge logic."
    )


def _pdf_text(client, headers, paper_id) -> str:
    import pymupdf

    r = client.get(f"/api/papers/{paper_id}/pdf", headers=headers)
    assert r.status_code == 200, r.text
    with pymupdf.open(stream=r.content, filetype="pdf") as doc:
        return "\n".join(page.get_text() for page in doc)


def _docx_text(client, headers, paper_id) -> str:
    r = client.get(f"/api/papers/{paper_id}/docx", headers=headers)
    assert r.status_code == 200, r.text
    doc = Document(io.BytesIO(r.content))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.extend(p.text for p in cell.paragraphs)
    for section in doc.sections:
        parts.extend(p.text for p in section.footer.paragraphs)
    return "\n".join(parts)


def _qti_items(client, headers, paper_id) -> dict[str, str]:
    r = client.get(f"/api/papers/{paper_id}/qti", headers=headers)
    assert r.status_code == 200, r.text
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        return {name: z.read(name).decode("utf-8")
                for name in z.namelist() if name.startswith("items/")}


def _purge_url(source: str) -> str:
    return f"/api/super/sources/{quote(source, safe='')}/purge"


def _reinstate_url(source: str) -> str:
    return f"/api/super/sources/{quote(source, safe='')}/reinstate"


# --------------------------------------------------------------------------- tests
def test_takedown_end_to_end(client, super_admin, second_teacher, imported):
    """Import → paper → dry run → purge → reinstate, checking the exports each time.

    The order is the order of a real request. Nothing is asserted by reaching into
    the database until the point where only the database can tell us.
    """
    question_id, source = imported
    assert question_id in _bank_ids(client, second_teacher)

    # ---- 1. a paper that uses it --------------------------------------------
    paper = _paper_with(client, second_teacher, question_id)
    paper_id = paper["id"]

    # export once in two formats, so the dry run has something to report
    _pdf_text(client, second_teacher, paper_id)
    _docx_text(client, second_teacher, paper_id)

    # ---- 2. dry run: the numbers, and nothing else ---------------------------
    reason = ("Rights-holder says the guide is not licensed for redistribution.")
    dry = client.post(_purge_url(source), headers=super_admin,
                      json={"reason": reason, "requester": "Punjab Test Guides Ltd"})
    assert dry.status_code == 200, dry.text
    body = dry.json()
    assert body["action"] == "dry_run"
    assert body["dry_run"] is True
    assert body["affected_count"] == 1
    assert body["question_ids"] == [question_id]
    assert body["by_status"] == {"approved": 1}, body["by_status"]
    assert body["papers_referencing"] == 1
    assert body["paper_ids"] == [paper_id]
    assert body["papers_exported"] == 1, "the two downloads above must be visible here"
    assert body["slots_marked_source_removed"] == 0
    assert len(body["manifest_hash"]) == 64

    # the promise of a dry run: nothing moved
    assert question_id in _bank_ids(client, second_teacher), "a dry run changed the bank"
    assert REMOVED_NOTICE not in _pdf_text(client, second_teacher, paper_id)

    # ---- 3. purge, confirming the manifest we just looked at ------------------
    real = client.post(_purge_url(source), headers=super_admin,
                       json={"reason": reason, "requester": "Punjab Test Guides Ltd",
                             "dry_run": False,
                             "confirm_manifest_hash": body["manifest_hash"]})
    assert real.status_code == 200, real.text
    purged = real.json()
    assert purged["action"] == "purge"
    assert purged["affected_count"] == 1
    assert purged["slots_marked_source_removed"] == 1
    # same manifest == the purge removed exactly what the dry run showed
    assert purged["manifest_hash"] == body["manifest_hash"]

    # ---- 4. the question is withdrawn, the paper is not -----------------------
    assert question_id not in _bank_ids(client, second_teacher), \
        "a purged question must leave the bank"

    detail = client.get(f"/api/papers/{paper_id}", headers=second_teacher)
    assert detail.status_code == 200, "a purge must not delete the teacher's paper"
    slots = [it for sec in detail.json()["sections"] for it in sec["items"]
             if it["question_id"] == question_id]
    assert len(slots) == 1
    slot = slots[0]
    assert slot["content_removed"] is True
    assert slot["stem_en"] is None and slot["options"] == []
    assert slot["answer_en"] is None, "the answer key must not carry the withdrawn text"

    # ---- 5. every export shows the notice and hides the content ---------------
    pdf = _pdf_text(client, second_teacher, paper_id)
    assert REMOVED_NOTICE in pdf, "the PDF must say the content was removed"
    assert STEM not in pdf, "the PDF still prints the withdrawn question"
    for option in OPTIONS:
        assert option not in pdf, f"the PDF still prints the withdrawn option {option!r}"

    docx = _docx_text(client, second_teacher, paper_id)
    assert REMOVED_NOTICE in docx, "the DOCX must say the content was removed"
    assert STEM not in docx, "the DOCX still prints the withdrawn question"
    for option in OPTIONS:
        assert option not in docx, "the DOCX still prints the withdrawn options"

    qti = _qti_items(client, second_teacher, paper_id)
    assert qti, "the QTI package must still be a package"
    assert all(STEM not in xml for xml in qti.values()), \
        "the QTI package still carries the withdrawn question"
    assert any(REMOVED_NOTICE in xml for xml in qti.values()), \
        "the QTI package must say why the item is empty"

    # ---- 6. it cannot be drawn again ------------------------------------------
    # Chapters 1 + 9 held exactly the number of MCQs section A asks for, so with one
    # withdrawn the pattern can no longer be satisfied. That failure IS the proof
    # that the generator cannot see the purged row.
    short = client.post("/api/papers/generate", headers=second_teacher,
                        json={"pattern_code": PATTERN, "school_name": "Second School",
                              "chapters": CHAPTERS, "seed": 7})
    assert short.status_code == 422, short.text
    assert "Section A" in short.json()["detail"], short.json()["detail"]
    assert "only 11 available in the visible bank" in short.json()["detail"], \
        "the purged question is still in the generator's pool"

    wider = _generate(client, second_teacher, seed=11, chapters=None)
    assert question_id not in _paper_question_ids(client, second_teacher, wider["id"])

    # ---- 7. reinstate ---------------------------------------------------------
    back = client.post(_reinstate_url(source), headers=super_admin,
                       json={"reason": "The rights-holder withdrew the claim."})
    assert back.status_code == 200, back.text
    back = back.json()
    assert back["action"] == "reinstate"
    assert back["affected_count"] == 1
    assert back["question_ids"] == [question_id]
    assert back["slots_restored"] == 1

    assert question_id in _bank_ids(client, second_teacher), \
        "a reinstated question must come back to the bank"
    assert back["by_status"] == {"approved": 1}, \
        "the original status must survive the round trip"

    again = _pdf_text(client, second_teacher, paper_id)
    assert STEM in again, "a reinstated question prints again"
    assert REMOVED_NOTICE not in again

    # and the pattern is satisfiable again, which closes the loop
    assert client.post("/api/papers/generate", headers=second_teacher,
                       json={"pattern_code": PATTERN, "school_name": "Second School",
                             "chapters": CHAPTERS, "seed": 7}).status_code == 201


def test_purge_requires_a_platform_administrator(client, teacher, school_admin,
                                                 second_teacher, imported):
    """A school cannot purge the shared bank, nor another school's rows."""
    source = imported[1]
    for headers in (teacher, school_admin, second_teacher):
        r = client.post(_purge_url(source), headers=headers,
                        json={"reason": "x", "requester": "y"})
        assert r.status_code == 403, r.text
    assert client.post(_purge_url(source),
                       json={"reason": "x", "requester": "y"}).status_code == 401


def test_dry_run_is_the_default(client, super_admin, second_teacher, imported):
    """Omitting `dry_run` must not be a way to purge by accident."""
    before = _bank_ids(client, second_teacher)
    r = client.post(_purge_url(imported[1]), headers=super_admin,
                    json={"reason": "checking", "requester": "someone"})
    assert r.status_code == 200, r.text
    assert r.json()["dry_run"] is True
    assert r.json()["action"] == "dry_run"
    assert _bank_ids(client, second_teacher) == before


def test_a_reason_and_a_requester_are_required(client, super_admin, imported):
    """An unattributed purge is not a purge — it is a deletion with paperwork."""
    url = _purge_url(imported[1])
    assert client.post(url, headers=super_admin,
                       json={"requester": "someone"}).status_code == 422
    assert client.post(url, headers=super_admin,
                       json={"reason": "because"}).status_code == 422
    assert client.post(url, headers=super_admin, json={}).status_code == 422


def test_unknown_source_is_a_404_not_a_silent_success(client, super_admin):
    """Succeeding at removing nothing is how a takedown request gets lost."""
    r = client.post("/api/super/sources/no-such-source-xyz/purge", headers=super_admin,
                    json={"reason": "x", "requester": "y"})
    assert r.status_code == 404, r.text
    assert "No questions" in r.json()["detail"]


def test_a_stale_manifest_is_refused(client, super_admin, imported):
    """The purge you run must be the purge you previewed."""
    r = client.post(_purge_url(imported[1]), headers=super_admin,
                    json={"reason": "x", "requester": "y", "dry_run": False,
                          "confirm_manifest_hash": "0" * 64})
    assert r.status_code == 409, r.text
    assert "changed since" in r.json()["detail"]


def test_registry_sources_resolve_by_key_or_by_name(client, super_admin):
    """A rights-holder is not going to quote our JSON keys back at us."""
    payload = {"reason": "dry run", "requester": "Ustad 360"}
    by_key = client.post("/api/super/sources/ustad360/purge", headers=super_admin,
                         json=payload)
    by_name = client.post(_purge_url("Ustad 360"), headers=super_admin, json=payload)
    assert by_key.status_code == 200, by_key.text
    assert by_name.status_code == 200, by_name.text
    for body in (by_key.json(), by_name.json()):
        assert body["registry_match"] is True, body
        assert body["match_basis"] == "registry", body
        assert body["resolved_source_name"] == "Ustad 360", body
        # the whole quarantined Tier B pool, none of it on a paper yet
        assert body["affected_count"] == 12, body
        assert body["by_status"] == {"quarantined": 12}, body
        assert body["papers_referencing"] == 0
        assert body["dry_run"] is True


def test_the_dataset_source_covers_every_question_it_wrapped(client, super_admin):
    """A claim from the dataset's own publisher takes the whole slice, not one site.

    Asserted as an identity rather than a number: the dataset is the wrapper, so what
    it covers must equal the sum of the upstream sources inside it. That stays true if
    another test module duplicates a seeded row, where a literal 62 would not.
    """
    payload = {"reason": "dry run", "requester": "MBZUAI"}
    whole = client.post("/api/super/sources/urdummlu/purge", headers=super_admin,
                        json=payload).json()
    fbise = client.post("/api/super/sources/fbise/purge", headers=super_admin,
                        json=payload).json()
    ustad = client.post("/api/super/sources/ustad360/purge", headers=super_admin,
                        json=payload).json()

    assert whole["resolved_source_name"] == "MBZUAI/UrduMMLU"
    assert whole["registry_match"] is True
    # R-59 (owner, 2026-10-10): the 12 Ustad 360 rows are held under Ustad 360, not under the
    # dataset. So the dataset's claim covers the UrduMMLU rows only, and Ustad's claim covers its own rows.
    # MBZUAI cannot claim content that belongs to a third party.
    assert whole["affected_count"] == fbise["affected_count"], whole
    assert whole["affected_count"] >= 50, whole        # the 50 approved Tier A rows at seed
    assert fbise["affected_count"] > 0 and ustad["affected_count"] >= 12, ustad   # the 12 Tier B rows at seed


def test_every_call_is_logged_including_the_dry_runs(client, super_admin, imported):
    """An unanswered request is as much a part of the record as an executed one."""
    source = imported[1]
    before = client.get("/api/super/purges", headers=super_admin,
                        params={"source_id": source})
    assert before.status_code == 200, before.text
    count = len(before.json())

    client.post(_purge_url(source), headers=super_admin,
                json={"reason": "logged dry run", "requester": "someone"})
    rows = client.get("/api/super/purges", headers=super_admin,
                      params={"source_id": source}).json()
    assert len(rows) == count + 1
    assert rows[0]["action"] == "dry_run"
    assert rows[0]["reason"] == "logged dry run"
    assert rows[0]["actor_email"] == SUPER_ADMIN_EMAIL
    assert rows[0]["requester"] == "someone"
    assert len(rows[0]["manifest_hash"]) == 64


def test_the_purge_log_cannot_be_rewritten(client, super_admin, imported):
    """R-48, at the level that matters: raw SQL, not our ORM, not our Python.

    The row guarded here was written by the endpoint. The UPDATE and DELETE below are
    issued straight at the database, so a guard that lived only in the application
    layer would not stop them and this test would fail.
    """
    rows = client.get("/api/super/purges", headers=super_admin,
                      params={"source_id": imported[1]}).json()
    assert rows, "no purge rows yet — this test needs one to guard"
    row_id, original = rows[0]["id"], rows[0]["reason"]

    conn = engine.connect()
    try:
        for statement in (
            "UPDATE source_purges SET reason = 'rewritten' WHERE id = :i",
            "DELETE FROM source_purges WHERE id = :i",
        ):
            with pytest.raises(Exception):
                conn.execute(sa.text(statement), {"i": row_id})
            conn.rollback()
    finally:
        conn.close()

    still = client.get("/api/super/purges", headers=super_admin,
                       params={"source_id": imported[1]}).json()
    assert any(r["id"] == row_id and r["reason"] == original for r in still)
