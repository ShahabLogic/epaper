"""Phase E: OMR answer sheets. Paper-bound (counts the paper's MCQs) and standalone (by count)."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import omr
from app.database import get_db
from app.models import PaperQuestion, PaperSection, Question
from app.repository import PaperRepository
from app.security import require_teacher
from app.tenancy import TenantScope

router = APIRouter(tags=["omr"])


def _respond(pdf: bytes, fmt: str, filename: str) -> Response:
    if fmt == "png":
        return Response(content=omr.render_png(pdf), media_type="image/png",
                        headers={"Content-Disposition": f'inline; filename="{filename}.png"'})
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{filename}.pdf"'})


@router.post("/api/papers/{paper_id}/omr-sheet")
def paper_omr_sheet(
    paper_id: int,
    format: str = Query("pdf", pattern="^(pdf|png)$"),
    choices: int = Query(4, ge=4, le=5),
    student_info: bool = Query(True),
    bubble_style: str = Query("circle", pattern="^(circle|circle_letter|filled_oval)$"),
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """One OMR sheet for this paper: as many questions as the paper has MCQs (item_type 'mcq')."""
    paper = PaperRepository.get_scoped(scope, db, paper_id)   # 404 across tenants
    mcq_count = db.execute(
        select(PaperQuestion.id)
        .join(PaperSection, PaperSection.id == PaperQuestion.paper_section_id)
        .join(Question, Question.id == PaperQuestion.question_id)
        .where(PaperSection.paper_id == paper.id, Question.item_type == "mcq")
    ).all()
    if not mcq_count:
        raise HTTPException(422, "This paper has no MCQs, so there is nothing to bubble")
    try:
        pdf = omr.render_omr_pdf(
            questions=len(mcq_count), choices=choices, student_info=student_info,
            bubble_style=bubble_style, school_name=paper.school_name or scope.school_name,
            exam_title=paper.title_en, exam_date=datetime.now().strftime("%d %b %Y"),
            paper_code=paper.code)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return _respond(pdf, format, f"omr-{paper.code}")


@router.post("/api/tools/omr-sheet")
def standalone_omr_sheet(
    questions: int = Query(..., ge=1, le=omr.MAX_QUESTIONS),
    format: str = Query("pdf", pattern="^(pdf|png)$"),
    choices: int = Query(4, ge=4, le=5),
    student_info: bool = Query(True),
    bubble_style: str = Query("circle", pattern="^(circle|circle_letter|filled_oval)$"),
    school_name: str = Query("", max_length=80),
    exam_title: str = Query("Examination", max_length=90),
    scope: TenantScope = Depends(require_teacher),
):
    """The standalone sheet builder: pick a question count, get a printable sheet."""
    try:
        pdf = omr.render_omr_pdf(
            questions=questions, choices=choices, student_info=student_info, bubble_style=bubble_style,
            school_name=school_name or scope.school_name, exam_title=exam_title,
            exam_date=datetime.now().strftime("%d %b %Y"), paper_code="")
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return _respond(pdf, format, f"omr-{questions}q")
