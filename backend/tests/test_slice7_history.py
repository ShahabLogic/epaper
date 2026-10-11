"""Slice 7 — pagination, version history, analytics, near-duplicate review, takedown list.

Each test states the rule it checks. They run against the application through the same
`client` fixture the other slices use, so the schema, seed and append-only guards are the
ones a real install gets.

Run:  cd backend && python3 -m pytest tests/test_slice7_history.py -q
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Isolate this module from the live dev database (slice1.db). Without this, running the
# file alone seeded fixtures and duplicate decisions into the owner's data (found in the
# Slice 7 walkthrough). Must run before app.config is imported.
import os  # noqa: E402
import tempfile  # noqa: E402
_slice7_tmp = tempfile.NamedTemporaryFile(prefix="test_slice7_", suffix=".db", delete=False)
os.environ["DATABASE_URL"] = f"sqlite:///{_slice7_tmp.name}"

from app.config import (  # noqa: E402
    SCHOOL_ADMIN_EMAIL,
    SCHOOL_ADMIN_PASSWORD,
    SUPER_ADMIN_EMAIL,
    SUPER_ADMIN_PASSWORD,
    TEACHER_EMAIL,
    TEACHER_PASSWORD,
)

OTHER_TEACHER = ("teacher@second.pk", "physics123")

MCQ_OPTIONS = [
    {"label": "A", "text": "2 N", "is_correct": False},
    {"label": "B", "text": "6 N", "is_correct": False},
    {"label": "C", "text": "8 N", "is_correct": True},
    {"label": "D", "text": "10 N", "is_correct": False},
]


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app) as c:
        yield c


def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def teacher(client):
    return _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)


@pytest.fixture(scope="module")
def principal(client):
    return _login(client, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)


@pytest.fixture(scope="module")
def super_admin(client):
    return _login(client, SUPER_ADMIN_EMAIL, SUPER_ADMIN_PASSWORD)


@pytest.fixture(scope="module")
def other_teacher(client):
    return _login(client, *OTHER_TEACHER)


def _new_mcq(client, headers, stem_en=None, stem_ur=None, chapter=3, bloom=3):
    payload = {
        "class_level": 9, "subject": "Physics", "chapter_no": chapter, "item_type": "mcq",
        "difficulty": "medium", "bloom_level": bloom, "marks": 1,
        "answer_en": "8 N", "options": MCQ_OPTIONS, "slo_ids": [],
    }
    if stem_en is not None:
        payload["stem_en"] = stem_en
    if stem_ur is not None:
        payload["stem_ur"] = stem_ur
    r = client.post("/api/questions", headers=headers, json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def _ids(rows):
    return [row["id"] for row in rows]


# ---------------------------------------------------------------------------
# D-13 — pagination
# ---------------------------------------------------------------------------
def test_pagination_preserves_filters(client, teacher):
    """The total and the pages describe the WHOLE filtered set. Filters are applied before
    the page is cut, so paging through a filter returns exactly that filter's rows once each,
    and nothing from outside it."""
    # make sure the filtered slice is bigger than one page, so paging is real
    for n in range(30):
        # Distinct tokens per probe. Identical stems formed ~4,000 near-duplicate pairs
        # and buried the Urdu pair the duplicate test looks for (see its docstring).
        _new_mcq(client, teacher, stem_en=f"Pagination probe {n}: alpha{n}x beta{n}y gamma{n}z.")

    filt = {"chapter_no": 3, "item_type": "mcq"}
    first = client.get("/api/questions/page", headers=teacher,
                       params={**filt, "limit": 10, "offset": 0})
    assert first.status_code == 200, first.text
    body = first.json()
    total = body["total"]
    assert total > 10, "the probe needs more than one page to mean anything"
    assert len(body["items"]) == 10 and body["limit"] == 10 and body["offset"] == 0

    collected = []
    offset = 0
    while True:
        page = client.get("/api/questions/page", headers=teacher,
                          params={**filt, "limit": 10, "offset": offset}).json()
        assert page["total"] == total, "the total must not move between pages"
        if not page["items"]:
            break
        assert all(i["chapter_no"] == 3 and i["item_type"] == "mcq" for i in page["items"])
        collected.extend(_ids(page["items"]))
        offset += 10
    assert len(collected) == total
    assert len(set(collected)) == total, "no row may appear on two pages"

    # the unpaged list, under the same filter, is the same set
    full = client.get("/api/questions", headers=teacher,
                      params={**filt, "limit": 1000}).json()
    assert set(_ids(full)) == set(collected)

    # a page past the end is empty, not an error, and still reports the total
    past = client.get("/api/questions/page", headers=teacher,
                      params={**filt, "limit": 10, "offset": total + 50}).json()
    assert past["items"] == [] and past["total"] == total

    # the SLO filter is part of the same builder: its total is computed over the whole set
    slo_total = client.get("/api/questions/page", headers=teacher,
                           params={"slo_code": "NO-SUCH-SLO", "limit": 5}).json()
    assert slo_total["total"] == 0 and slo_total["items"] == []


def test_pagination_rejects_out_of_range_sizes(client, teacher):
    assert client.get("/api/questions/page", headers=teacher,
                      params={"limit": 500}).status_code == 422
    assert client.get("/api/questions/page", headers=teacher,
                      params={"offset": -1}).status_code == 422


# ---------------------------------------------------------------------------
# Version history
# ---------------------------------------------------------------------------
def test_version_history_round_trip(client, teacher, principal):
    """Create -> edit -> export -> restore. Each step appends a revision; restore re-applies
    the editable details and never changes the question list; history keeps every state."""
    gen = client.post("/api/papers/generate", headers=teacher, json={
        "pattern_code": "PB-BISE-C9-PHY", "seed": 7001, "session_label": "Round trip"})
    assert gen.status_code == 201, gen.text
    paper = gen.json()
    pid = paper["id"]
    original_title = paper["title_en"]

    revs = client.get(f"/api/papers/{pid}/revisions", headers=teacher).json()
    assert [r["action"] for r in revs] == ["create"]
    assert revs[0]["revision_no"] == 1 and revs[0]["is_current"] is True

    edited = client.patch(f"/api/papers/{pid}", headers=teacher,
                          json={"title_en": "Round trip — edited title"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["title_en"] == "Round trip — edited title"

    # a no-op edit appends nothing
    client.patch(f"/api/papers/{pid}", headers=teacher,
                 json={"title_en": "Round trip — edited title"})

    pdf = client.get(f"/api/papers/{pid}/pdf", headers=teacher)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"

    revs = client.get(f"/api/papers/{pid}/revisions", headers=teacher).json()
    assert [r["action"] for r in revs] == ["export", "edit", "create"], \
        "newest first; the no-op edit must not have appended a revision"
    assert revs[0]["is_current"] is True and revs[1]["is_current"] is False, \
        "export and edit share one state; only the newer one is current"
    assert "PDF" in revs[0]["note"]
    assert revs[0]["actor_email"] == TEACHER_EMAIL

    diff = client.get(f"/api/papers/{pid}/revisions/diff", headers=teacher,
                      params={"from_rev": 1, "to_rev": 2}).json()
    assert diff["identical"] is False
    assert [c["field"] for c in diff["meta_changes"]] == ["title_en"]
    assert diff["structure_changed"] is False

    restored = client.post(f"/api/papers/{pid}/revisions/1/restore", headers=teacher)
    assert restored.status_code == 200, restored.text
    result = restored.json()
    assert result["applied_fields"] == ["title_en"]
    assert result["new_revision_no"] == 4   # create, edit, export, then this restore
    assert result["not_applied"]["structure_changed"] is False
    assert result["paper"]["title_en"] == original_title
    assert [i["question_id"] for s in result["paper"]["sections"] for i in s["items"]] == \
        [i["question_id"] for s in paper["sections"] for i in s["items"]], \
        "a restore must never change the question list"

    now = client.get(f"/api/papers/{pid}/revisions/diff", headers=teacher,
                     params={"from_rev": 1}).json()
    assert now["identical"] is True and now["to"] == "current"

    again = client.post(f"/api/papers/{pid}/revisions/1/restore", headers=teacher).json()
    assert again["applied_fields"] == [] and again["new_revision_no"] is None, \
        "restoring what is already current appends nothing"

    final = client.get(f"/api/papers/{pid}/revisions", headers=teacher).json()
    assert [r["action"] for r in final] == ["restore", "export", "edit", "create"]
    assert [r["is_current"] for r in final].count(True) == 1

    # the older snapshot is still there, readable, unchanged
    v2 = client.get(f"/api/papers/{pid}/revisions/2", headers=teacher).json()
    assert v2["snapshot"]["meta"]["title_en"] == "Round trip — edited title"
    assert client.get(f"/api/papers/{pid}/revisions/99", headers=teacher).status_code == 404

    # another school cannot see this paper's history at all
    other = client.get(f"/api/papers/{pid}/revisions", headers=other_teacher_headers(client))
    assert other.status_code == 404


def other_teacher_headers(client):
    return _login(client, *OTHER_TEACHER)


def test_revisions_are_append_only_in_the_database(client, teacher):
    """R-48 applies to the new history tables: the database refuses UPDATE and DELETE."""
    from sqlalchemy import text

    from app.database import engine

    pid = client.post("/api/papers/generate", headers=teacher, json={
        "pattern_code": "PB-BISE-C9-PHY", "seed": 7002}).json()["id"]
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM paper_revisions WHERE paper_id = :p"),
                            {"p": pid}).scalar() == 1
    with pytest.raises(Exception, match="append-only"):
        with engine.begin() as conn:
            conn.execute(text("UPDATE paper_revisions SET note = 'rewritten' WHERE paper_id = :p"),
                         {"p": pid})
    with pytest.raises(Exception, match="append-only"):
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM paper_revisions WHERE paper_id = :p"), {"p": pid})


def test_variant_creation_records_each_sibling(client, teacher):
    pid = client.post("/api/papers/generate", headers=teacher, json={
        "pattern_code": "PB-BISE-C9-PHY", "seed": 7003}).json()["id"]
    r = client.post(f"/api/papers/{pid}/variants", headers=teacher, json={"count": 1})
    assert r.status_code == 201, r.text
    family = r.json()
    sibling = family["variants"][0]["id"]
    revs = client.get(f"/api/papers/{sibling}/revisions", headers=teacher).json()
    assert revs[-1]["action"] == "create" and "Variant" in revs[-1]["note"]


# ---------------------------------------------------------------------------
# D-02 — near-duplicates (scan + decision)
# ---------------------------------------------------------------------------
URDU_STEM = "کسی جسم کی کمیت 4 کلوگرام ہے اور وہ 2 میٹر فی سیکنڈ مربع سے حرکت کرتا ہے اس پر کتنی قوت لگتی ہے"
URDU_NEAR = "کسی جسم کی کمیت 4 کلوگرام ہے اور وہ 2 میٹر فی سیکنڈ مربع سے حرکت کرتا ہے اس پر کتنی طاقت لگتی ہے"


def test_near_duplicate_scan_covers_urdu_stems(client, teacher, principal):
    """The scan used to tokenise ASCII only, so Urdu-only stems were never compared (40 of
    the 50 Tier A rows). A near-identical Urdu pair must now be found."""
    a = _new_mcq(client, teacher, stem_ur=URDU_STEM, chapter=3)
    b = _new_mcq(client, teacher, stem_ur=URDU_NEAR, chapter=3)
    queue = client.get("/api/admin/duplicates", headers=principal).json()
    low, high = sorted([a["id"], b["id"]])
    pairs = [p for p in queue["open"] if {p["low"]["id"], p["high"]["id"]} == {low, high}]
    assert len(pairs) == 1, "the Urdu pair must be surfaced"
    assert pairs[0]["similarity"] >= 0.55
    assert pairs[0]["low"]["is_urdu"] is True


def test_duplicate_decision_archives_only_the_editable_copy(client, teacher, principal):
    a = _new_mcq(client, teacher, stem_ur=URDU_STEM + " مزید", chapter=3)
    b = _new_mcq(client, teacher, stem_ur=URDU_NEAR + " مزید", chapter=3)
    low, high = sorted([a["id"], b["id"]])
    body = {"low_id": low, "high_id": high, "decision": "archive_high",
            "note": "Same question, typo fixed in one copy"}
    r = client.post("/api/admin/duplicates/decide", headers=principal, json=body)
    assert r.status_code == 201, r.text
    assert r.json()["archived"] is True

    queue = client.get("/api/admin/duplicates", headers=principal).json()
    assert not any({p["low"]["id"], p["high"]["id"]} == {low, high} for p in queue["open"])
    decided = [p for p in queue["decided"] if p["low"]["id"] == low and p["high"]["id"] == high]
    assert decided and decided[0]["decision"]["decision"] == "archive_high"

    listed = client.get("/api/questions", headers=principal,
                        params={"chapter_no": 3, "item_type": "mcq", "limit": 1000}).json()
    assert high not in _ids(listed), "an archived copy leaves the bank"
    assert low in _ids(listed)

    # a decision is append-only: deciding again writes a second row, and the latest wins
    again = client.post("/api/admin/duplicates/decide", headers=principal, json={
        "low_id": low, "high_id": high, "decision": "keep_both"})
    assert again.status_code == 201


def test_duplicate_decision_refuses_to_archive_a_shared_question(client, teacher, principal):
    shared = client.get("/api/questions", headers=principal,
                        params={"ownership": "shared", "item_type": "mcq", "limit": 1}).json()
    assert shared, "the seed bank has shared MCQs"
    s = shared[0]
    copy = _new_mcq(client, teacher, stem_en=s["stem_en"] or "shared probe", chapter=s["chapter_no"])
    low, high = sorted([s["id"], copy["id"]])
    shared_is_low = (low == s["id"])
    decision = "archive_low" if shared_is_low else "archive_high"
    r = client.post("/api/admin/duplicates/decide", headers=principal, json={
        "low_id": low, "high_id": high, "decision": decision})
    assert r.status_code == 409, r.text
    assert "shared board question" in r.json()["detail"]


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------
def test_analytics_endpoints_return_expected_shapes(client, principal, teacher):
    r = client.get("/api/admin/analytics", headers=principal)
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) >= {"generated_at", "school", "bank", "heatmap", "usage", "teachers"}

    assert set(body["bank"]) == {"visible", "shared", "own", "archived_own"}
    assert body["bank"]["visible"] == body["bank"]["shared"] + body["bank"]["own"]

    heat = body["heatmap"]
    assert [c["chapter_no"] for c in heat["chapters"]] == list(range(1, 10))
    assert [b["level"] for b in heat["bloom_levels"]] == list(range(1, 7))
    assert len(heat["cells"]) == 9 and all(len(row) == 6 for row in heat["cells"])
    assert sum(sum(row) for row in heat["cells"]) <= body["bank"]["visible"]
    assert heat["max"] == max(max(row) for row in heat["cells"])

    usage = body["usage"]
    assert set(usage) == {"papers", "questions_used", "never_used", "top"}
    assert len(usage["top"]) <= 15
    counts = [t["usage_count"] for t in usage["top"]]
    assert counts == sorted(counts, reverse=True)

    assert body["teachers"], "the school has staff"
    for t in body["teachers"]:
        assert set(t) == {"user_id", "full_name", "email", "role", "papers_created",
                          "papers_exported", "last_paper_at", "flags_raised",
                          "questions_authored"}
        assert t["papers_exported"] <= t["papers_created"]
    emails = {t["email"] for t in body["teachers"]}
    assert TEACHER_EMAIL in emails

    # the duplicate queue has its own shape
    dup = client.get("/api/admin/duplicates", headers=principal).json()
    assert set(dup) == {"threshold", "open", "open_total", "decided", "decided_total"}
    assert dup["threshold"] == 0.55

    # staff and students do not see the school's analytics
    assert client.get("/api/admin/analytics", headers=teacher).status_code == 403


def test_analytics_is_scoped_to_the_callers_school(client, principal):
    """The staff list is this school's only: the Second School's teacher is not in it."""
    mine = client.get("/api/admin/analytics", headers=principal).json()
    emails = {t["email"] for t in mine["teachers"]}
    assert TEACHER_EMAIL in emails
    assert OTHER_TEACHER[0] not in emails, "another school's staff never appear here"


# ---------------------------------------------------------------------------
# D-12 — the source list behind the takedown screen
# ---------------------------------------------------------------------------
def test_super_sources_lists_registry_and_database_sources(client, super_admin, teacher):
    r = client.get("/api/super/sources", headers=super_admin)
    assert r.status_code == 200, r.text
    rows = r.json()["sources"]
    assert rows, "the registry has sources"
    keys = {"source_id", "name", "match_basis", "tier", "live_count", "quarantined_count",
            "purged_count", "values", "last_action", "last_action_at"}
    for row in rows:
        assert keys <= set(row)
        assert row["match_basis"] in ("registry", "database")
        assert row["live_count"] >= 0 and row["purged_count"] >= 0
    ids = [row["source_id"] for row in rows]
    assert len(ids) == len(set(ids)), "one row per source"
    # the school admin and the teacher cannot reach the platform source list
    assert client.get("/api/super/sources", headers=teacher).status_code in (401, 403)


def test_duplicate_queue_is_capped_and_reports_totals(client, principal):
    """A school with templated wording can have thousands of pairs. The queue must cap what
    it returns, say how many exist, and keep the most similar first."""
    full = client.get("/api/admin/duplicates", headers=principal).json()
    capped = client.get("/api/admin/duplicates", headers=principal, params={"limit": 2}).json()
    assert len(capped["open"]) <= 2
    assert capped["open_total"] == full["open_total"] >= len(full["open"])
    assert capped["open"] == full["open"][:2]
    assert len(full["decided"]) <= 50
    assert full["decided_total"] >= len(full["decided"])


def test_bloom_meter_counts_the_same_set_as_the_pager(client, teacher):
    """The Bloom meter is computed over the whole filtered set, not the visible page. Its
    total must equal the pager's total for the same filter."""
    filt = {"class_level": 9, "subject": "Physics", "chapter_no": 3, "item_type": "mcq"}
    meter = client.get("/api/questions/bloom", headers=teacher, params=filt).json()
    page = client.get("/api/questions/page", headers=teacher,
                      params={**filt, "limit": 1, "offset": 0}).json()
    assert sum(row["count"] for row in meter["rows"]) == page["total"] > 1
