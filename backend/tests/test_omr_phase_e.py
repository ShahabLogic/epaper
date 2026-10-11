"""Phase E: OMR sheets. Bubbles are read back from the rendered PDF, not trusted from the code."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import omr
from app.config import TEACHER_EMAIL, TEACHER_PASSWORD
from app.database import SessionLocal
from app.main import app
from app.models import BoardPattern, Paper, PaperQuestion, PaperSection, Question, User


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def teacher(client):
    r = client.post("/api/auth/login", json={"email": TEACHER_EMAIL, "password": TEACHER_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_omr_sheet_renders_correct_bubble_count(client, teacher):
    # standalone: 25 questions, 4 choices, no student block -> exactly 100 bubbles
    r = client.post("/api/tools/omr-sheet", params={"questions": 25, "choices": 4, "student_info": False},
                    headers=teacher)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf" and r.content[:4] == b"%PDF"
    assert omr.count_bubbles(r.content) == 25 * 4 == omr.layout_counts(25, 4, False)["total_bubbles"]
    # with the student block and 5 choices: 25x5 MCQ bubbles plus 6x10 roll-number bubbles
    r2 = client.post("/api/tools/omr-sheet", params={"questions": 25, "choices": 5, "student_info": True,
                                                     "bubble_style": "circle_letter"}, headers=teacher)
    assert omr.count_bubbles(r2.content) == 25 * 5 + 6 * 10
    # PNG is the same sheet, rasterised
    png = client.post("/api/tools/omr-sheet", params={"questions": 5, "format": "png"}, headers=teacher)
    assert png.headers["content-type"] == "image/png" and png.content[:8] == b"\x89PNG\r\n\x1a\n"
    # refused cleanly, not drawn wrong
    assert client.post("/api/tools/omr-sheet", params={"questions": 101}, headers=teacher).status_code == 422
    assert client.post("/api/tools/omr-sheet", params={"questions": 10, "choices": 3}, headers=teacher).status_code == 422


def _paper_with_mcqs(n_mcq: int, n_other: int = 0):
    """A paper in the teacher's school, built from approved MCQs in the bank (+ optional short items)."""
    with SessionLocal() as db:
        teacher = db.execute(select(User).where(User.email == TEACHER_EMAIL)).scalar_one()
        pattern = db.execute(select(BoardPattern).limit(1)).scalars().first()
        mcqs = db.execute(select(Question).where(Question.item_type == "mcq", Question.status == "approved",
                                                 Question.school_id.is_(None)).limit(n_mcq)).scalars().all()
        assert len(mcqs) == n_mcq, "bank needs approved MCQs for this test"
        code = f"OMR{uuid.uuid4().hex[:8]}"
        paper = Paper(code=code, school_id=teacher.school_id, created_by=teacher.id, pattern_id=pattern.id,
                      title_en="OMR test paper", class_level=9, subject="Physics", duration_minutes=30,
                      total_marks=n_mcq, school_name="Demo School", shuffle_seed=1)
        db.add(paper)
        db.flush()
        sec = PaperSection(paper_id=paper.id, code="A", title_en="MCQs", items_to_attempt=n_mcq,
                           marks_per_item=1, section_marks=n_mcq)
        db.add(sec)
        db.flush()
        for i, q in enumerate(mcqs):
            db.add(PaperQuestion(paper_section_id=sec.id, question_id=q.id, sort_order=i, marks=1))
        db.commit()
        return paper.id, code


def test_omr_sheet_matches_paper_mcq_count(client, teacher):
    paper_id, code = _paper_with_mcqs(7)
    r = client.post(f"/api/papers/{paper_id}/omr-sheet", params={"choices": 4, "student_info": False},
                    headers=teacher)
    assert r.status_code == 200, r.text
    assert omr.count_bubbles(r.content) == 7 * 4          # the paper's 7 MCQs, four bubbles each
    assert r.headers["content-disposition"].startswith(f'inline; filename="omr-{code}.pdf"')
    png = client.post(f"/api/papers/{paper_id}/omr-sheet", params={"format": "png"}, headers=teacher)
    assert png.headers["content-type"] == "image/png"
    # a paper that does not exist, or belongs to another school, is a plain 404
    assert client.post("/api/papers/999999/omr-sheet", headers=teacher).status_code == 404
