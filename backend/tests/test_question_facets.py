"""Part I facets: subjects and topics for the question-bank cascade, scoped like every other read.

Every write goes to the throwaway test database (conftest.py). Nothing here touches dev.db.
"""
import pytest
from fastapi.testclient import TestClient

from sqlalchemy import select

from app.config import TEACHER_EMAIL, TEACHER_PASSWORD
from app.database import SessionLocal
from app.main import app
from app.models import Question

FACET_TOPIC = "Facet test topic"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def teacher(client):
    r = client.post("/api/auth/login", json={"email": TEACHER_EMAIL, "password": TEACHER_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def topic_row():
    """Give one seeded Physics 9 row a topic so the cascade has something to show. The test
    database is throwaway; the row is restored afterwards anyway."""
    with SessionLocal() as db:
        q = db.execute(
            select(Question).where(
                Question.class_level == 9, Question.subject == "Physics",
                Question.status == "approved", Question.school_id.is_(None),
            )
        ).scalars().first()
        qid, chapter, old = q.id, q.chapter_no, q.topic
        q.topic = FACET_TOPIC
        db.commit()
    yield qid, chapter
    with SessionLocal() as db:
        db.get(Question, qid).topic = old
        db.commit()


def test_facets_need_a_login(client):
    assert client.get("/api/questions/subjects?class_level=9").status_code == 401
    assert client.get("/api/questions/topics?class_level=9&subject=Physics").status_code == 401


def test_subjects_for_a_class_are_sorted_strings(client, teacher):
    subs = client.get("/api/questions/subjects?class_level=9", headers=teacher).json()
    assert "Physics" in subs
    assert subs == sorted(subs)
    assert all(isinstance(s, str) and s for s in subs)


def test_a_class_with_no_questions_has_no_subjects(client, teacher):
    # Classes 1 to 8 have no rows in the bank. The selector must show an empty list, not an error.
    assert client.get("/api/questions/subjects?class_level=1", headers=teacher).json() == []


def test_topic_list_cascades_by_chapter(client, teacher):
    all_topics = client.get(
        "/api/questions/topics?class_level=9&subject=Physics", headers=teacher
    ).json()
    assert all(isinstance(t, str) and t.strip() for t in all_topics)
    assert len(all_topics) == len(set(all_topics))
    chapters = client.get("/api/questions/chapters?class_level=9&subject=Physics", headers=teacher).json()
    for ch in chapters:
        within = client.get(
            f"/api/questions/topics?class_level=9&subject=Physics&chapter_no={ch['chapter_no']}",
            headers=teacher,
        ).json()
        assert set(within) <= set(all_topics)


def test_a_topic_from_the_list_filters_the_page(client, teacher, topic_row):
    qid, chapter = topic_row
    topics = client.get("/api/questions/topics?class_level=9&subject=Physics", headers=teacher).json()
    assert FACET_TOPIC in topics
    within = client.get(
        f"/api/questions/topics?class_level=9&subject=Physics&chapter_no={chapter}", headers=teacher
    ).json()
    assert FACET_TOPIC in within
    page = client.get(
        "/api/questions/page",
        params={"class_level": 9, "subject": "Physics", "topic": FACET_TOPIC, "limit": 5},
        headers=teacher,
    ).json()
    assert page["total"] == 1
    assert [item["id"] for item in page["items"]] == [qid]
    # Same topic under a different class: nothing matches, so the header count is 0.
    wrong_class = client.get(
        "/api/questions/page",
        params={"class_level": 1, "subject": "Physics", "topic": FACET_TOPIC, "limit": 1},
        headers=teacher,
    ).json()
    assert wrong_class["total"] == 0
