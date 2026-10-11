"""Phase D: mark-based search on /api/questions/page, and saved searches. Each test uses its own subject."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.config import TEACHER_EMAIL, TEACHER_PASSWORD
from app.database import SessionLocal
from app.main import app
from app.models import Question


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def teacher(client):
    r = client.post("/api/auth/login", json={"email": TEACHER_EMAIL, "password": TEACHER_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _seed_bank(subject: str, marks_list):
    """Approved global questions in a subject nobody else uses, one per entry in marks_list."""
    with SessionLocal() as db:
        for i, m in enumerate(marks_list):
            db.add(Question(
                code=f"PDT-{uuid.uuid4().hex[:10]}", school_id=None, class_level=9, subject=subject,
                chapter_no=1, item_type="short", language="ur", marks=m,
                stem_ur=f"سوال {i} {subject}", status="approved", tier="C",
                source_dataset="test/phase-d", license="CC-BY-4.0", attribution_text="test",
                ingested_at="2026-10-10T00:00:00+00:00", source_type="dataset",
                board="BISE Multan", year=2025, topic="Motion",
            ))
        db.commit()


def test_mark_filter_returns_only_matching(client, teacher):
    subject = f"Phys{uuid.uuid4().hex[:8]}"
    _seed_bank(subject, [1, 2, 5, 5, 10])
    r = client.get("/api/questions/page", params={"subject": subject, "marks": [1, 5]}, headers=teacher)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 3                                     # 1, 5, 5 — not 2, 10
    assert all(item["marks"] in (1, 5) for item in body["items"])
    # the filter survives pagination: page 2 of the same filter is still inside the same set
    p2 = client.get("/api/questions/page", params={"subject": subject, "marks": [1, 5], "limit": 2, "offset": 2},
                    headers=teacher).json()
    assert p2["total"] == 3 and len(p2["items"]) == 1 and p2["items"][0]["marks"] in (1, 5)
    # combined with source type and topic
    combo = client.get("/api/questions/page", params={"subject": subject, "marks": [2, 10],
                                                      "source_types": ["dataset"], "topic": "Motion",
                                                      "board": "BISE Multan", "year": 2025},
                       headers=teacher).json()
    assert combo["total"] == 2 and {i["marks"] for i in combo["items"]} == {2, 10}
    none = client.get("/api/questions/page", params={"subject": subject, "source_types": ["ai_generated"]},
                      headers=teacher).json()
    assert none["total"] == 0


def test_saved_search_round_trip(client, teacher):
    subject = f"Chem{uuid.uuid4().hex[:8]}"
    _seed_bank(subject, [2, 2, 3])
    filters = {"subject": subject, "marks": [2, 3], "source_types": ["dataset"]}
    r = client.post("/api/saved-searches", json={"name": "My Search", "scope": "personal", "filters": filters},
                    headers=teacher)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert r.json()["filters"] == filters and r.json()["archived_at"] is None
    listed = client.get("/api/saved-searches", headers=teacher).json()
    assert any(s["id"] == sid for s in listed)
    run = client.get(f"/api/saved-searches/{sid}/run", headers=teacher).json()
    page = client.get("/api/questions/page", params={**filters}, headers=teacher).json()
    assert run["total"] == page["total"] == 3                    # a saved search agrees with the bank page
    # unknown filter keys are refused, not silently ignored
    bad = client.post("/api/saved-searches", json={"name": "x", "scope": "personal",
                                                   "filters": {"sql": "1=1"}}, headers=teacher)
    assert bad.status_code == 422
    # archive, never delete: it leaves the default list but stays visible with include_archived
    assert client.post(f"/api/saved-searches/{sid}/archive", headers=teacher).status_code == 200
    assert not any(s["id"] == sid for s in client.get("/api/saved-searches", headers=teacher).json())
    kept = [s for s in client.get("/api/saved-searches?include_archived=true", headers=teacher).json()
            if s["id"] == sid]
    assert kept and kept[0]["archived_at"] is not None


def test_include_past_and_model_checkboxes(client, teacher):
    subject = f"Bio{uuid.uuid4().hex[:8]}"
    with SessionLocal() as db:
        for st in ("past_paper", "model_paper", "dataset"):
            db.add(Question(
                code=f"PDT-{uuid.uuid4().hex[:10]}", school_id=None, class_level=9, subject=subject,
                chapter_no=1, item_type="short", language="ur", marks=1, stem_ur=f"{st} {subject}",
                status="approved", tier="C", source_dataset="test/phase-d", license="CC-BY-4.0",
                attribution_text="test", ingested_at="2026-10-10T00:00:00+00:00", source_type=st,
            ))
        db.commit()

    def total(**extra):
        return client.get("/api/questions/page", params={"subject": subject, **extra},
                          headers=teacher).json()["total"]

    assert total() == 3                                              # both checkboxes default on
    assert total(include_past="false") == 2
    assert total(include_model="false") == 2
    assert total(include_past="false", include_model="false") == 1   # only the dataset row remains


def test_saved_search_scope_visibility(client, teacher):
    """Personal searches belong to their owner; school searches belong to the school. Students
    may keep personal searches but cannot publish one to the school. Other schools see neither."""
    from app.config import OTHER_TEACHER_EMAIL, OTHER_TEACHER_PASSWORD, STUDENT_EMAIL, STUDENT_PASSWORD

    def login(email, password):
        r = client.post("/api/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    student = login(STUDENT_EMAIL, STUDENT_PASSWORD)
    other = login(OTHER_TEACHER_EMAIL, OTHER_TEACHER_PASSWORD)
    mine = client.post("/api/saved-searches", headers=teacher, json={
        "name": f"personal {uuid.uuid4().hex[:6]}", "scope": "personal", "filters": {"marks": [1]}}).json()["id"]
    shared = client.post("/api/saved-searches", headers=teacher, json={
        "name": f"school {uuid.uuid4().hex[:6]}", "scope": "school", "filters": {"marks": [2]}}).json()["id"]

    student_ids = {s["id"] for s in client.get("/api/saved-searches", headers=student).json()}
    assert shared in student_ids and mine not in student_ids       # school visible, personal hidden
    assert client.get(f"/api/saved-searches/{mine}/run", headers=student).status_code == 404
    assert client.post("/api/saved-searches", headers=student,
                       json={"name": "x", "scope": "school", "filters": {}}).status_code == 403
    other_ids = {s["id"] for s in client.get("/api/saved-searches", headers=other).json()}
    assert shared not in other_ids and mine not in other_ids       # another school sees neither
    assert client.get(f"/api/saved-searches/{shared}/run", headers=other).status_code == 404


def test_model_paper_badge_is_distinct_from_past_paper():
    """Model papers wear their own badge everywhere (owner, 2026-10-10)."""
    from types import SimpleNamespace as N

    from app.provenance import badge_for_question

    base = dict(status="approved", tier="A", board="BIEK", year=2026, session="Annual",
                source_url="https://biek.edu.pk/x.pdf", license=None, source_dataset=None, license_url=None)
    model = badge_for_question(N(source_type="model_paper", **base))
    past = badge_for_question(N(source_type="past_paper", **{**base, "board": "BISE Multan"}))
    assert model["label"].startswith("Model paper · BIEK · 2026")
    assert past["label"].startswith("Board past paper · BISE Multan · 2026")
    assert model["tooltip"] and model["link"] == "https://biek.edu.pk/x.pdf"
