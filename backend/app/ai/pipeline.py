"""The pipeline: ground → generate → validate → judge → dedupe → land as drafts.

This is the shape `docs/01-research-report.md` §5 took from `TheFierroS/askesis`, with
one addition that is not optional in a school context: after dedupe comes an **approval
gate**. Nothing this pipeline produces is usable until a teacher says so.

    source text ──► chunk ──► retrieve the passage about the topic
                                     │
                                     ▼
                              generate (provider A)
                                     │
                       ┌─────────────┼─────────────┐
                       ▼             ▼             ▼
                  validate      judge (provider B)   dedupe vs bank
                  (shape)       (worth having?)     (do we have it?)
                       └─────────────┼─────────────┘
                                     ▼
                          land as status='draft'
                                     │
                                     ▼
                        ⚠ HUMAN APPROVES — THEN it enters the bank

Two things are worth stating explicitly, because they are the difference between this
being a feature and being a liability:

**The judge is a different provider instance.** With a real backend, `AI_JUDGE_MODEL`
should name a different model from `AI_MODEL`. The check only means something if the
thing checking is not the thing that wrote it. The offline provider honours this too —
the generator object extracts, the judge object verifies.

**Rejection is recorded, not swallowed.** Every item that fails a gate is stored on the
run with its reasons. "I asked for ten and got six" must have a visible answer, and that
answer is two duplicates, one ungrounded, one malformed.

A run that produces nothing is a legitimate outcome and returns an empty list with an
explanation — it is never padded out to make the numbers look good.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app import marks_guard
from app.ai import validation
from app.ai.base import ProviderError, ProviderInfo, extract_json_object
from app.ai.grounding import chunk_text, extract_pdf_text, retrieve
from app.ai.providers import get_judge_provider, get_provider
from app.ai.validation import DraftItem, class_label
from app.config import AI_DEDUPE_THRESHOLD
from app.models import AIGeneration, Question, QuestionOption

log = logging.getLogger("paperdesk.ai")

#: Ask for more than we need, because some will be rejected. The oversample is bounded
#: so a run can't quietly turn into a hundred requests.
OVERSAMPLE = 2
MAX_REQUESTED = 20

#: What we tell a model. Note the last line: it must say "no" rather than improvise.
GENERATOR_SYSTEM = (
    "You write exam questions for Pakistani schools. You work ONLY from the passage you "
    "are given and never from your own knowledge of the subject. If the passage does not "
    "support a question, return fewer items rather than inventing one. Reply in JSON only."
)

GENERATOR_TEMPLATE = """Write {count} {item_type} question(s) for {class_level} {subject}, chapter {chapter_no}{topic_clause}.

Rules:
- Use ONLY the passage below. Every answer must be supported by it.
- The question must be answerable by a student who has read the passage and nothing else.
- item type: {item_type}
- Do not repeat an idea you have already used in this response.
- Return JSON only: {{"items": [ ... ]}}
{shape}

<passage>
{passage}
</passage>"""

SHAPE = {
    "mcq": (
        '  For an mcq: {"item_type":"mcq","stem_en":"...","options":[{"label":"A","text":"...",'
        '"is_correct":false}, ... x4 exactly one true],"answer_en":"...","bloom_level":2,'
        '"difficulty":"medium","grounding_quote":"the passage sentence this came from"}'
    ),
    "short": (
        '  For a short item: {"item_type":"short","stem_en":"...","answer_en":"2-3 sentence '
        'model answer","bloom_level":2,"difficulty":"medium","grounding_quote":"..."}'
    ),
    "long": (
        '  For a long item: {"item_type":"long","stem_en":"...","answer_en":"full model answer '
        'a teacher can mark against","bloom_level":3,"difficulty":"medium","grounding_quote":"..."}'
    ),
}


class PipelineError(RuntimeError):
    """The run could not be carried out at all (bad source, provider unreachable).

    Distinct from a run that *completed with rejections*, which is a success."""


@dataclass
class GenerationRequest:
    class_level: int
    subject: str
    chapter_no: int
    item_type: str                      # mcq | short | long
    count: int
    topic: str = ""
    source_kind: str = "topic"          # topic | text | pdf
    source_text: str = ""
    source_name: str | None = None
    source_pdf: bytes | None = None
    bloom_level: int | None = None
    difficulty: str | None = None


@dataclass
class GenerationResult:
    generation: AIGeneration
    drafts: list[Question] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    provider: ProviderInfo | None = None
    judge_provider: ProviderInfo | None = None
    passage: str = ""


# ---------------------------------------------------------------------------


def _resolve_source(req: GenerationRequest) -> tuple[str, str, str | None]:
    """Return (text, source_kind, source_name) or raise `PipelineError`.

    Three ways in, one of which is a refusal:
      * `pdf`  — text is extracted from the upload, with the page count reported;
      * `text` — the teacher pasted the passage;
      * `topic` — no source at all, so the SLO/topic becomes the query. This is the
        weakest mode and is labelled as such: with no passage there is nothing to ground
        against, so every item will fail the grounding check and the run will return
        nothing. That is the honest outcome — the alternative is letting a model invent
        questions about a chapter it has never seen.
    """
    if req.source_kind == "pdf":
        if not req.source_pdf:
            raise PipelineError("No PDF was attached.")
        try:
            text, pages = extract_pdf_text(req.source_pdf)
        except Exception as exc:
            raise PipelineError(f"Could not read that PDF: {exc}") from exc
        if len(text.strip()) < 200:
            raise PipelineError(
                f"Only {len(text.strip())} characters of text could be extracted from "
                f"{pages} page(s). This looks like a scan or an image-only PDF. Paste the "
                f"chapter text instead, or run it through OCR first."
            )
        return text, "pdf", req.source_name or "uploaded PDF"

    if req.source_kind == "text":
        text = (req.source_text or "").strip()
        if len(text) < 200:
            raise PipelineError(
                "That passage is too short to generate from (200 characters minimum). "
                "Paste the section of the chapter you want questions on."
            )
        return text, "text", req.source_name or "pasted text"

    raise PipelineError(
        "No source text was supplied. AI generation works from a chapter passage you "
        "provide — either paste the text or attach the PDF. Generating from a topic "
        "alone would mean inventing questions about a chapter the model has not read, "
        "which is exactly what this feature must not do."
    )


def run_generation(
    db: Session,
    *,
    scope,
    req: GenerationRequest,
    now: datetime | None = None,
) -> GenerationResult:
    """Run the whole pipeline and record it. Never raises for a bad *item* — only for a
    bad *run* (`PipelineError`)."""
    now = now or datetime.now(timezone.utc)
    count = max(1, min(int(req.count), MAX_REQUESTED))

    source_text, source_kind, source_name = _resolve_source(req)

    # --- ground ------------------------------------------------------------
    chunks = chunk_text(source_text)
    if not chunks:
        raise PipelineError("Could not break that text into passages worth generating from.")
    query = " ".join(filter(None, [req.topic, req.subject, f"chapter {req.chapter_no}"]))
    picked = retrieve(chunks, query, top_k=1) or chunks[:1]
    passage = picked[0].text

    # --- providers ---------------------------------------------------------
    provider = get_provider()
    judge_provider = get_judge_provider()

    generation = AIGeneration(
        school_id=scope.school_id,
        user_id=scope.user_id,
        provider=getattr(provider.info, "name", "unknown"),
        model=getattr(provider.info, "model", "unknown"),
        judge_model=getattr(judge_provider.info, "model", None),
        is_real_model=bool(getattr(provider.info, "is_real_model", False)),
        source_kind=source_kind,
        source_name=source_name,
        source_chars=len(source_text),
        topic=req.topic or None,
        passage_preview=passage[:400],
        class_level=req.class_level,
        subject=req.subject,
        chapter_no=req.chapter_no,
        item_type=req.item_type,
        requested_count=count,
        status="complete",
        created_at=now,
    )
    db.add(generation)
    db.flush()  # so drafts can point at it

    # --- generate ----------------------------------------------------------
    prompt = GENERATOR_TEMPLATE.format(
        count=count * OVERSAMPLE,
        item_type=req.item_type,
        # class 0 is the unassigned sentinel (BIEK model papers with no class in the header): never "Class 0"
        class_level=class_label(req.class_level),
        subject=req.subject,
        chapter_no=req.chapter_no,
        topic_clause=f', on "{req.topic}"' if req.topic else "",
        shape=SHAPE.get(req.item_type, SHAPE["mcq"]),
        passage=passage[:6000],
    )
    try:
        raw = provider.complete(system=GENERATOR_SYSTEM, user=prompt)
    except ProviderError as exc:
        generation.status = "failed"
        generation.error = str(exc)
        generation.finished_at = datetime.now(timezone.utc)
        db.commit()
        raise PipelineError(str(exc)) from exc

    items: list[DraftItem] = validation.parse_items(raw)
    if not items:
        # Two very different outcomes hide behind "no items", and the audit record has
        # to tell them apart:
        #   * the reply could not be read at all      -> a FAILED run (our/provider bug)
        #   * it was read fine and simply offered none -> a COMPLETE run that kept zero
        # The second is a legitimate answer, not an error: short or repetitive passages
        # genuinely have nothing worth asking about, and reporting that as a failure
        # would teach a teacher to distrust the counter.
        readable = extract_json_object(raw) is not None
        generation.produced_count = 0
        generation.kept_count = 0
        generation.rejected_count = 0
        generation.finished_at = datetime.now(timezone.utc)
        if readable:
            generation.status = "complete"
            generation.error = (
                "The provider produced no questions from this passage. Nothing was "
                "saved. A short or repetitive passage often yields nothing — try a "
                "longer section with more distinct ideas in it."
            )
            db.commit()
            return GenerationResult(
                generation=generation,
                drafts=[],
                rejected=[],
                provider=provider.info,
                judge_provider=judge_provider.info,
                passage=passage,
            )
        generation.status = "failed"
        generation.error = "The provider returned a response we could not read as questions."
        db.commit()
        raise PipelineError(
            "The provider returned a response we could not read as questions. Nothing "
            "was saved. Try again, or paste a longer passage."
        )

    # --- the three gates ---------------------------------------------------
    existing = [
        (code, stem)
        for code, stem in db.query(Question.code, Question.stem_en).filter(
            Question.class_level == req.class_level,
            Question.subject == req.subject,
            Question.item_type == req.item_type,
            Question.status != "draft",
        ).all()
    ]

    kept: list[DraftItem] = []
    rejected: list[dict] = []

    for item in items:
        # gate 1 — shape
        problems = validation.validate(item)
        if problems:
            item.reject("; ".join(problems))
            rejected.append({"stem": item.stem_en[:180], "reasons": item.reject_reasons})
            continue

        # gate 2 — the judge (a different provider instance)
        passes, notes = validation.judge(
            item,
            provider=judge_provider,
            passage=passage,
            class_level=req.class_level,
            subject=req.subject,
        )
        item.judge_notes = notes
        if not passes:
            item.reject(notes)
            rejected.append({"stem": item.stem_en[:180], "reasons": item.reject_reasons})
            continue

        # gate 3 — dedupe against the bank (and against this run's own keeps)
        score, nearest = validation.nearest_neighbour(item, existing)
        for already in kept:
            s2, _ = validation.nearest_neighbour(
                already, [(None, item.stem_en)]  # type: ignore[list-item]
            )
            if s2 > score:
                score, nearest = s2, f"another item in this run ({already.stem_en[:40]}…)"
        item.similarity = round(score, 3)
        item.nearest_code = nearest
        if validation.is_duplicate(score):
            item.reject(
                f"too similar to {nearest or 'an existing question'} "
                f"({score:.0%} — threshold {AI_DEDUPE_THRESHOLD:.0%})"
            )
            rejected.append({"stem": item.stem_en[:180], "reasons": item.reject_reasons})
            continue

        item.verdict = "pass"
        kept.append(item)
        existing.append((None, item.stem_en))  # so the run doesn't duplicate itself
        if len(kept) >= count:
            break

    # --- land as drafts ----------------------------------------------------
    drafts: list[Question] = []
    for item in kept:
        _pattern_marks = marks_guard.expected_marks(req.class_level, req.subject, item.item_type)
        q = Question(
            code=_draft_code(db, req, item),
            school_id=scope.school_id,
            class_level=req.class_level,
            subject=req.subject,
            chapter_no=req.chapter_no,
            item_type=item.item_type,
            language="en",
            difficulty=req.difficulty or item.difficulty,
            bloom_level=req.bloom_level or item.bloom_level,
            # R-66: marks come from the governing pattern for this class and subject, never a constant.
            # When no pattern covers the subject the marks cannot be inferred: they are set to 1 and
            # flagged `no_pattern` so a reviewer sees it before approval.
            marks=(_pattern_marks if _pattern_marks is not None else 1),
            marks_check=(None if _pattern_marks is not None else marks_guard.NO_PATTERN),
            stem_en=item.stem_en,
            answer_en=item.answer_en,
            # Six mandatory provenance fields — an AI item answers them too, and the
            # answers are deliberately NOT a licence: this is original output with no
            # third-party rights in it, attributed to the model that produced it.
            source_dataset=f"AI-generated ({provider.info.name})",
            source_url=None,
            license="School-owned original (AI-assisted)",
            license_url=None,
            attribution_text=(
                f"Generated by {provider.info.as_label()} for {req.subject} "
                f"Class {req.class_level}; reviewed and approved by a teacher."
            ),
            ingested_at=now.isoformat(),
            source_type="ai",
            status="draft",
            tier="C",
            created_by_user_id=scope.user_id,
            ai_generation_id=generation.id,
            ai_verdict=item.verdict,
            ai_verdict_notes=item.judge_notes,
            ai_grounding=item.grounding_quote or passage[:600],
            ai_similarity=item.similarity,
        )
        db.add(q)
        db.flush()
        for i, opt in enumerate(item.options):
            db.add(
                QuestionOption(
                    question_id=q.id,
                    label=opt["label"],
                    text=opt["text"],
                    is_correct=bool(opt["is_correct"]),
                    sort_order=i,
                )
            )
        drafts.append(q)

    generation.produced_count = len(items)
    generation.kept_count = len(drafts)
    generation.rejected_count = len(rejected)
    generation.rejected = json.dumps(rejected, ensure_ascii=False)[:8000] or None
    generation.finished_at = datetime.now(timezone.utc)
    db.commit()

    return GenerationResult(
        generation=generation,
        drafts=drafts,
        rejected=rejected,
        provider=provider.info,
        judge_provider=judge_provider.info,
        passage=passage,
    )


def _draft_code(db: Session, req: GenerationRequest, item: DraftItem) -> str:
    """`AI-9PHY-3-<hash>` — unmistakably machine-generated, even in a printed list."""
    import hashlib

    digest = hashlib.sha256(item.stem_en.encode()).hexdigest()[:4].upper()
    base = f"AI-{req.class_level}{req.subject[:3].upper()}-{req.chapter_no}-{digest}"
    code = base
    n = 1
    while db.query(Question.id).filter(Question.code == code).first():
        code = f"{base}-{n}"
        n += 1
    return code
