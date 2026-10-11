"""Slice 6 — the AI generation API.

Every route here is Teacher-or-above and tenant-scoped. Nothing in this module can put
a generated question into the bank: `run_generation` lands items as drafts and only
`POST /drafts/{id}/approve` promotes one, and that is a human action.

Two deliberate refusals, because a feature that quietly does the wrong thing is worse
than one that says no:

* **`source_kind=topic` is rejected** — with no passage there is nothing to ground
  against, so the model would be inventing questions about a chapter it never read.
* **A draft is invisible everywhere else** — not in `/api/questions`, not in a generated
  paper, not in an export. The only route that returns one is `/drafts`.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.ai.pipeline import GenerationRequest, PipelineError, run_generation
from app.ai.providers import get_judge_provider, get_provider
from app.database import get_db
from app.repository import QuestionRepository
from app.routers.questions import to_out
from app.schemas import (
    MarksOverrideIn,
    AIApproveIn,
    AIDraftOut,
    AIGenerateIn,
    AIGenerateOut,
    AIGenerationOut,
    AIProviderOut,
    AIRejectionOut,
    QuestionOut,
)
from app.security import require_teacher
from app.tenancy import TenantScope

router = APIRouter(prefix="/api/ai", tags=["ai"])

MAX_UPLOAD_BYTES = 12 * 1024 * 1024  # 12 MB — a chapter PDF, not a textbook


def _provider_out(info) -> AIProviderOut:
    return AIProviderOut(
        provider=getattr(info, "name", "unknown"),
        model=getattr(info, "model", "unknown"),
        is_real_model=bool(getattr(info, "is_real_model", False)),
        note=getattr(info, "note", ""),
        judge_model=None,
    )


def _generation_out(row) -> AIGenerationOut:
    rejected: list[AIRejectionOut] = []
    if row.rejected:
        try:
            rejected = [AIRejectionOut(**r) for r in json.loads(row.rejected)]
        except (ValueError, TypeError):
            rejected = []
    return AIGenerationOut(
        id=row.id,
        provider=row.provider,
        model=row.model,
        judge_model=row.judge_model,
        is_real_model=bool(row.is_real_model),
        source_kind=row.source_kind,
        source_name=row.source_name,
        topic=row.topic,
        class_level=row.class_level,
        subject=row.subject,
        chapter_no=row.chapter_no,
        item_type=row.item_type,
        requested_count=row.requested_count,
        produced_count=row.produced_count,
        kept_count=row.kept_count,
        rejected_count=row.rejected_count,
        rejected=rejected,
        status=row.status,
        error=row.error,
        created_at=row.created_at.isoformat() if row.created_at else "",
        finished_at=row.finished_at.isoformat() if row.finished_at else None,
        passage_preview=row.passage_preview,
    )


# ---------------------------------------------------------------------------


@router.get("/providers", response_model=dict)
def providers(scope: TenantScope = Depends(require_teacher)):
    """Which provider and judge would answer right now, and whether it is a real model.

    The UI calls this on load and says plainly when the answer is the offline
    deterministic provider. A teacher should never have to guess whether a language
    model wrote what they are about to approve.
    """
    gen, jud = get_provider(), get_judge_provider()
    out = _provider_out(gen.info)
    judge_out = _provider_out(jud.info)
    return {
        "provider": out,
        "judge": judge_out,
        "is_real_model": bool(gen.info.is_real_model),
        "dedupe_threshold": 0.55,
    }


@router.post("/generate", response_model=AIGenerateOut)
def generate(
    payload: AIGenerateIn,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Run the pipeline. Returns the drafts AND the rejects, with reasons.

    A 200 here does not mean "you got what you asked for" — it means the run completed
    and is reporting honestly. Read `kept_count` and `rejected`.
    """
    try:
        result = run_generation(
            db,
            scope=scope,
            req=GenerationRequest(
                class_level=payload.class_level,
                subject=payload.subject,
                chapter_no=payload.chapter_no,
                item_type=payload.item_type,
                count=payload.count,
                topic=payload.topic,
                source_kind=payload.source_kind,
                source_text=payload.source_text,
            ),
        )
    except PipelineError as exc:
        # A bad *run* (unreadable source, unreachable provider, nothing parseable) is a
        # 422: the request was well-formed but could not be carried out, and the message
        # says what to do about it.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc

    return AIGenerateOut(
        generation=_generation_out(result.generation),
        drafts=[to_out(q, scope.school_id, scope.school_name) for q in result.drafts],
        provider=_provider_out(result.provider),
        judge=_provider_out(result.judge_provider),
        passage=result.passage,
    )


@router.post("/generate/upload", response_model=AIGenerateOut)
async def generate_from_pdf(
    file: UploadFile = File(...),
    class_level: int = Form(9),
    subject: str = Form("Physics"),
    chapter_no: int = Form(1),
    item_type: str = Form("mcq"),
    count: int = Form(5),
    topic: str = Form(""),
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Generate from an uploaded chapter PDF. Text is extracted, never stored.

    The PDF bytes are read into memory, converted to text, and dropped. The run record
    keeps a 400-character preview of the *passage used*, which is enough to audit what
    the model saw without retaining the school's copy of a textbook chapter.
    """
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Attach a PDF file.")
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"That file is {len(data) / 1e6:.1f} MB; the limit is "
            f"{MAX_UPLOAD_BYTES / 1e6:.0f} MB. Upload the chapter you want questions on.",
        )
    try:
        result = run_generation(
            db,
            scope=scope,
            req=GenerationRequest(
                class_level=class_level,
                subject=subject,
                chapter_no=chapter_no,
                item_type=item_type,
                count=count,
                topic=topic,
                source_kind="pdf",
                source_pdf=data,
                source_name=file.filename,
            ),
        )
    except PipelineError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc

    return AIGenerateOut(
        generation=_generation_out(result.generation),
        drafts=[to_out(q, scope.school_id, scope.school_name) for q in result.drafts],
        provider=_provider_out(result.provider),
        judge=_provider_out(result.judge_provider),
        passage=result.passage,
    )


@router.get("/drafts", response_model=list[AIDraftOut])
def list_drafts(
    generation_id: int | None = None,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """The review queue — the only place a draft can be seen."""
    rows = QuestionRepository.ai_drafts(scope, db, generation_id=generation_id)
    return [
        AIDraftOut(
            question=to_out(q, scope.school_id, scope.school_name),
            verdict=q.ai_verdict,
            verdict_notes=q.ai_verdict_notes,
            grounding=q.ai_grounding,
            similarity=q.ai_similarity,
            generation_id=q.ai_generation_id,
        )
        for q in rows
    ]


@router.post("/drafts/{question_id}/approve", response_model=QuestionOut)
def approve_draft(
    question_id: int,
    body: MarksOverrideIn | None = None,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Promote one draft into the bank. This is the gate.

    Approving does not launder provenance: the row keeps `source_type='ai'` and so
    keeps the `[AI-generated · unverified]` badge for the rest of its life, on the
    question, in the bank, and on any paper it is printed on. It means "a teacher read
    this and stands behind it" — not "this is now a board question".
    """
    q = QuestionRepository.approve_ai_draft(
        scope, db, question_id=question_id, user_id=scope.user_id,
        marks_override_reason=(body.marks_override_reason if body else None),
    )
    return to_out(q, scope.school_id, scope.school_name)


@router.post("/drafts/approve", response_model=list[QuestionOut])
def approve_many(
    payload: AIApproveIn,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Approve several at once. Same gate, applied per item — one bad id does not
    approve the rest silently, it fails the whole batch."""
    out = []
    for qid in payload.ids:
        out.append(
            QuestionRepository.approve_ai_draft(
                scope, db, question_id=qid, user_id=scope.user_id
            )
        )
    return [to_out(q, scope.school_id, scope.school_name) for q in out]


@router.delete("/drafts/{question_id}", status_code=204)
def reject_draft(
    question_id: int,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Throw a draft away. It was never in the bank and never reached a paper."""
    QuestionRepository.reject_ai_draft(scope, db, question_id=question_id)
    return None


@router.get("/generations", response_model=list[AIGenerationOut])
def list_generations(
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """This school's generation history — including the runs that kept nothing."""
    from app.models import AIGeneration
    from sqlalchemy import select

    rows = (
        db.execute(
            select(AIGeneration)
            .where(AIGeneration.school_id == scope.school_id)
            .order_by(AIGeneration.id.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    return [_generation_out(r) for r in rows]
