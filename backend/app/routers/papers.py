"""Papers + patterns router.

Slice 1 gave a teacher one paper. Slice 5 gives them the three things they do next:

* **variants** — `POST /papers/{id}/variants` draws A–Z siblings that avoid each
  other's questions, so a class split across rows is not all sitting the same paper;
* **DOCX** — the editable copy, for the school office that prints and tweaks;
* **QTI 2.1** — the same paper as an importable package for Moodle/Canvas.

All three go through the same tenant gate as everything else: another school's paper is
404, and a Student account cannot reach any of it.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.export.docx import render_paper_docx
from app.export.obligations import item_removed
from app.export.qti import render_paper_qti
from app.generator import GeneratorError, VariantError, generate_paper, generate_variants
from app.models import VARIANT_LETTERS, BoardPattern, Paper, PaperSection, PaperQuestion
from app.pdf.renderer import render_paper_pdf
from app import revisions
from app.models import User
from app.repository import PaperRepository, PatternRepository, QuestionRepository
from app.schemas import (
    CreateCustomPaperRequest,
    GeneratePaperRequest,
    PaperEdit,
    PaperOut,
    PatternOut,
    RestoreOut,
    RevisionOut,
    RevisionSummaryOut,
    VariantRequest,
    VariantSetOut,
)
from app.security import require_teacher
from app.tenancy import TenantScope

router = APIRouter(prefix="/api", tags=["papers"])


@router.get("/papers", response_model=list[PaperOut])
def list_papers(scope: TenantScope = Depends(require_teacher), db: Session = Depends(get_db)):
    """This school's papers, newest first. Never another school's."""
    return [_to_out(p) for p in PaperRepository.list_for_school(scope, db)]


@router.get("/patterns", response_model=list[PatternOut])
def list_patterns(scope: TenantScope = Depends(require_teacher), db: Session = Depends(get_db)):
    """Global board templates plus any pattern this school authored."""
    return PatternRepository.list_all(scope, db)


@router.post("/papers/generate", response_model=PaperOut, status_code=status.HTTP_201_CREATED)
def generate(
    payload: GeneratePaperRequest,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    pattern = PatternRepository.get_scoped(scope, db, payload.pattern_code)
    try:
        if payload.match_cognitive and not (pattern.cognitive_spec or {}).get("sections"):
            # the toggle is disabled for these in the UI; the API says so too
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "This pattern has no published cognitive spec — using chapter-only selection.",
            )
        paper = generate_paper(
            db, scope=scope, teacher_id=scope.user_id, pattern=pattern,
            school_name=payload.school_name, session_label=payload.session_label,
            watermark_text=payload.watermark_text, show_answer_key=payload.show_answer_key,
            seed=payload.seed, chapters=payload.chapters,
            cognitive_mode=payload.cognitive_mode if payload.match_cognitive else None,
        )
    except GeneratorError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    from app.invitations import audit

    audit(db, action="paper.generated", school_id=scope.school_id,
          actor=db.get(__import__("app.models", fromlist=["User"]).User, scope.user_id),
          entity="paper", entity_id=str(paper.id),
          detail={"pattern": pattern.code, "marks": paper.total_marks})
    actor = db.get(User, scope.user_id)
    revisions.record(db, paper, "create", note=f"Generated from {pattern.code}", actor=actor)
    db.commit()
    return _to_out(_load_paper(scope, db, paper.id))


@router.post("/papers/custom", response_model=PaperOut, status_code=status.HTTP_201_CREATED)
def create_custom_paper(
    payload: CreateCustomPaperRequest,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Create a customized examination paper from teacher-selected questions."""
    import secrets
    import random
    from app.invitations import audit

    if not payload.questions:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "At least one question is required.")

    # 1. Fetch each question scoped
    questions_ordered = []
    for item in payload.questions:
        q = QuestionRepository.get_scoped(scope, db, item.question_id)
        effective_marks = (
            item.marks
            if item.marks and item.marks > 0
            else (q.marks or (1 if q.item_type == "mcq" else (2 if q.item_type == "short" else 5)))
        )
        questions_ordered.append((q, effective_marks))

    # 2. Find pattern for foreign key requirement
    pattern = db.execute(
        select(BoardPattern).where(
            BoardPattern.class_level == payload.class_level,
            BoardPattern.subject == payload.subject,
        )
    ).scalars().first()
    if not pattern:
        pattern = db.execute(select(BoardPattern).order_by(BoardPattern.id)).scalars().first()
    if not pattern:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "No board pattern available.")

    # 3. Partition into sections:
    # A -> MCQs, B -> Short, C -> Long
    grouped: dict[str, list[tuple]] = {"mcq": [], "short": [], "long": []}
    for q, m in questions_ordered:
        t = q.item_type if q.item_type in grouped else "short"
        grouped[t].append((q, m))

    sections_to_add = []
    sec_meta = [
        ("mcq", "A", "Section A: Multiple Choice Questions", "Choose the correct option for each question.", 1),
        ("short", "B", "Section B: Short Answer Questions", "Write short answers to the following questions.", 2),
        ("long", "C", "Section C: Long / Detailed Questions", "Answer the following detailed questions.", 5),
    ]

    total_marks = 0
    sort_idx = 0
    for itype, code, sec_title, instr, default_m in sec_meta:
        sec_items = grouped[itype]
        if not sec_items:
            continue
        sec_marks = sum(m for _, m in sec_items)
        total_marks += sec_marks
        psec = PaperSection(
            code=code,
            title_en=sec_title,
            instruction_en=instr,
            items_to_attempt=len(sec_items),
            marks_per_item=sec_items[0][1] if sec_items else default_m,
            section_marks=sec_marks,
            sort_order=sort_idx,
        )
        for order, (q, m) in enumerate(sec_items):
            psec.items.append(
                PaperQuestion(
                    question_id=q.id,
                    sort_order=order,
                    marks=m,
                    block_label=f"Q.{order + 1}" if itype != "mcq" else None,
                    block_sort=0,
                    block_attempt=len(sec_items),
                )
            )
            q.usage_count = (q.usage_count or 0) + 1
            q.last_used_at = datetime.now(timezone.utc)
        sections_to_add.append(psec)
        sort_idx += 1

    has_tier_b = any(q.tier == "B" for q, _ in questions_ordered)
    title_en = payload.title_en or f"{payload.board} · Class {payload.class_level} {payload.subject} Examination"
    duration = payload.duration_minutes or max(30, min(180, int(total_marks * 1.5)))

    paper = Paper(
        code=f"PAP-{secrets.token_hex(4).upper()}",
        school_id=scope.school_id,
        created_by=scope.user_id,
        pattern_id=pattern.id,
        class_level=payload.class_level,
        subject=payload.subject,
        title_en=title_en,
        title_ur=None,
        school_name=payload.school_name,
        session_label=payload.session_label,
        watermark_text=payload.watermark_text,
        duration_minutes=duration,
        total_marks=total_marks,
        show_answer_key=payload.show_answer_key,
        shuffle_seed=random.randint(1000, 9999),
        chapter_filter=None,
        tier_b_enabled=bool(scope.allows_tier_b),
        contains_tier_b=has_tier_b,
    )
    paper.sections = sections_to_add

    db.add(paper)
    db.flush()

    actor = db.get(User, scope.user_id)
    revisions.record(db, paper, "create", note=f"Custom paper created with {len(payload.questions)} questions", actor=actor)
    audit(
        db,
        action="paper.generated",
        school_id=scope.school_id,
        actor=actor,
        entity="paper",
        entity_id=str(paper.id),
        detail={"type": "custom", "marks": total_marks, "board": payload.board, "questions": len(payload.questions)},
    )
    db.commit()
    return _to_out(_load_paper(scope, db, paper.id))



def _load_paper(scope: TenantScope, db: Session, paper_id: int) -> Paper:
    """Scoped fetch. Another school's paper returns 404, never 403."""
    return PaperRepository.get_scoped(scope, db, paper_id)


@router.get("/papers/{paper_id}", response_model=PaperOut)
def get_paper(
    paper_id: int, scope: TenantScope = Depends(require_teacher), db: Session = Depends(get_db)
):
    return _to_out(_load_paper(scope, db, paper_id))


# ---------------------------------------------------------------------------
# Downloads — one endpoint per format, all behind the same tenant gate
# ---------------------------------------------------------------------------

def _mark_exported(db: Session, paper: Paper, fmt: str = "file",
                   scope: TenantScope | None = None) -> None:
    """Record that a copy of this paper left the building.

    Slice 2.5. A timestamp, not a counter: what a takedown needs to answer is "was
    this already handed out", and a count would imply a precision we do not have
    (we cannot see a teacher printing a PDF twice).
    """
    paper.last_exported_at = datetime.now(timezone.utc)
    # Slice 7: the export is a version too — the snapshot is what was printed.
    actor = db.get(User, scope.user_id) if scope is not None else None
    revisions.record(db, paper, "export", note=f"Downloaded as {fmt.upper()}", actor=actor)
    db.commit()


def _filename(paper: Paper, ext: str) -> str:
    variant = f"-{paper.variant_code}" if paper.variant_code else ""
    return f"{paper.code}{variant}.{ext}"


@router.get("/papers/{paper_id}/pdf")
def download_pdf(
    paper_id: int, scope: TenantScope = Depends(require_teacher), db: Session = Depends(get_db)
):
    paper = _load_paper(scope, db, paper_id)
    _mark_exported(db, paper, "pdf", scope)
    return Response(
        content=render_paper_pdf(paper),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{_filename(paper, "pdf")}"'},
    )


@router.get("/papers/{paper_id}/docx")
def download_docx(
    paper_id: int, scope: TenantScope = Depends(require_teacher), db: Session = Depends(get_db)
):
    """The editable copy. Carries the same footer, source table and Tier B state as
    the PDF, because both are rendered from `app.export.obligations`."""
    paper = _load_paper(scope, db, paper_id)
    _mark_exported(db, paper, "docx", scope)
    return Response(
        content=render_paper_docx(paper),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": f'attachment; filename="{_filename(paper, "docx")}"',
        },
    )


@router.get("/papers/{paper_id}/qti")
def download_qti(
    paper_id: int, scope: TenantScope = Depends(require_teacher), db: Session = Depends(get_db)
):
    """A QTI 2.1 package: imsmanifest + assessment test + one item per question,
    importable by Moodle, Canvas and most other LMSs."""
    paper = _load_paper(scope, db, paper_id)
    _mark_exported(db, paper, "qti", scope)
    return Response(
        content=render_paper_qti(paper),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{_filename(paper, "qti.zip")}"',
        },
    )


# ---------------------------------------------------------------------------
# Slice 5 — A–Z variants
# ---------------------------------------------------------------------------

def _variant_set(scope: TenantScope, db: Session, paper: Paper) -> VariantSetOut:
    members = PaperRepository.family(scope, db, paper)
    overlap = PaperRepository.family_overlap(scope, db, members)
    root = members[0]
    taken = {m.variant_code for m in members if m.variant_code}
    return VariantSetOut(
        base=_to_out(root),
        variants=[_to_out(m) for m in members[1:]],
        overlap=overlap,
        fully_disjoint=all(not row["shared"] for row in overlap),
        total_letters_used=len(taken),
        letters_remaining=[letter for letter in VARIANT_LETTERS if letter not in taken],
    )


@router.get("/papers/{paper_id}/variants", response_model=VariantSetOut)
def list_variants(
    paper_id: int, scope: TenantScope = Depends(require_teacher), db: Session = Depends(get_db)
):
    """This paper's family — the base plus its A–Z siblings — and how much they
    actually differ. A paper that was never given siblings is a family of one."""
    return _variant_set(scope, db, _load_paper(scope, db, paper_id))


@router.post("/papers/{paper_id}/variants", response_model=VariantSetOut,
             status_code=status.HTTP_201_CREATED)
def create_variants(
    paper_id: int,
    payload: VariantRequest,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Draw `count` more variants of this paper, preferring questions the family has
    not used yet.

    Fails loudly rather than quietly: if the visible bank cannot cover the request the
    generator raises (422) instead of printing a paper with holes, and if the family is
    out of letters A–Z the request is refused (409)."""
    paper = _load_paper(scope, db, paper_id)
    try:
        _root, created = generate_variants(
            db, scope=scope, teacher_id=paper.created_by, base=paper, count=payload.count,
        )
    except VariantError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except GeneratorError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    actor = db.get(User, scope.user_id)
    for member in created:
        revisions.record(db, member, "create",
                         note=f"Variant {member.variant_code} of {_root.code}", actor=actor)
    if _root.variant_code:
        revisions.record_if_changed(db, _root, "edit",
                                    note=f"Given variant letter {_root.variant_code}", actor=actor)
    db.commit()
    db.expire_all()
    return _variant_set(scope, db, _load_paper(scope, db, created[-1].id if created else paper_id))


# ---------------------------------------------------------------------------
# Slice 7 — edit, version history, restore
# ---------------------------------------------------------------------------
_NULLABLE_EDITABLE = {"title_ur", "session_label", "watermark_text"}


@router.patch("/papers/{paper_id}", response_model=PaperOut)
def edit_paper(
    paper_id: int,
    payload: PaperEdit,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Change the paper's editable details. Structure (questions, marks, sections) is
    fixed once generated. A change appends an `edit` revision; a no-op appends nothing."""
    paper = _load_paper(scope, db, paper_id)
    raw = payload.model_dump(exclude_unset=True)
    changes: dict = {}
    for key, value in raw.items():
        if value is None and key not in _NULLABLE_EDITABLE:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{key} cannot be empty")
        if key in _NULLABLE_EDITABLE and isinstance(value, str) and not value.strip():
            value = None
        elif isinstance(value, str):
            value = value.strip()
        changes[key] = value
    revisions.edit(db, paper, changes, db.get(User, scope.user_id))
    db.commit()
    return _to_out(_load_paper(scope, db, paper_id))


@router.get("/papers/{paper_id}/revisions", response_model=list[RevisionSummaryOut])
def list_revisions(
    paper_id: int, scope: TenantScope = Depends(require_teacher), db: Session = Depends(get_db)
):
    """Every version of this paper, newest first. The first sight of an old paper adds
    its baseline."""
    paper = _load_paper(scope, db, paper_id)
    before = revisions.latest(db, paper.id)
    revisions.ensure_baseline(db, paper)
    if before is None:
        db.commit()
    current_no = revisions.current_revision_no(db, paper)
    rows = db.execute(
        select(revisions.PaperRevision)
        .where(revisions.PaperRevision.paper_id == paper.id)
        .order_by(revisions.PaperRevision.revision_no.desc())
    ).scalars().all()
    return [
        RevisionSummaryOut(
            revision_no=r.revision_no, action=r.action, note=r.note, created_at=r.created_at,
            actor_email=r.actor_email, content_hash=r.content_hash,
            is_current=(r.revision_no == current_no),
        )
        for r in rows
    ]


@router.get("/papers/{paper_id}/revisions/diff")
def diff_revisions(
    paper_id: int,
    from_rev: int = Query(..., ge=1),
    to_rev: int | None = Query(None, ge=1, description="Omit to compare against the current paper"),
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    paper = _load_paper(scope, db, paper_id)
    a = revisions.get_revision(db, paper, from_rev).snapshot
    if to_rev is None:
        b, label = revisions.snapshot(paper), "current"
    else:
        b, label = revisions.get_revision(db, paper, to_rev).snapshot, f"v{to_rev}"
    return {"from": f"v{from_rev}", "to": label, **revisions.diff(a, b)}


@router.get("/papers/{paper_id}/revisions/{revision_no}", response_model=RevisionOut)
def get_revision(
    paper_id: int, revision_no: int,
    scope: TenantScope = Depends(require_teacher), db: Session = Depends(get_db),
):
    paper = _load_paper(scope, db, paper_id)
    r = revisions.get_revision(db, paper, revision_no)
    return RevisionOut(
        revision_no=r.revision_no, action=r.action, note=r.note, created_at=r.created_at,
        actor_email=r.actor_email, content_hash=r.content_hash, snapshot=r.snapshot,
        is_current=(r.revision_no == revisions.current_revision_no(db, paper)),
    )


@router.post("/papers/{paper_id}/revisions/{revision_no}/restore", response_model=RestoreOut)
def restore_revision(
    paper_id: int, revision_no: int,
    scope: TenantScope = Depends(require_teacher), db: Session = Depends(get_db),
):
    """Re-apply an older version's editable details. Questions and structure are reported
    in `not_applied` and are not changed. The restore is appended as a new revision."""
    paper = _load_paper(scope, db, paper_id)
    target = revisions.get_revision(db, paper, revision_no)
    result = revisions.restore(db, paper, target, db.get(User, scope.user_id))
    db.commit()
    rev = result["revision"]
    return RestoreOut(
        applied_fields=result["applied_fields"],
        not_applied=result["not_applied"],
        new_revision_no=rev.revision_no if rev else None,
        paper=_to_out(_load_paper(scope, db, paper_id)),
    )


def _to_out(paper: Paper) -> PaperOut:
    sections = []
    contains_tier_a = False
    for sec in sorted(paper.sections, key=lambda s: s.sort_order):
        items = []
        for it in sorted(sec.items, key=lambda i: i.sort_order):
            q = it.question
            if q.tier == "A":
                contains_tier_a = True
            # Slice 2.5: the paper survives a purge, the withdrawn text does not —
            # not on paper, and not over this API either.
            removed = item_removed(it)
            items.append({
                "sort_order": it.sort_order, "question_id": q.id, "code": q.code,
                "stem_en": None if removed else q.stem_en,
                "stem_ur": None if removed else q.stem_ur,
                "answer_en": None if removed else q.answer_en,
                "options": [] if removed else [
                    {"label": o.label, "text": o.text, "is_correct": o.is_correct}
                    for o in q.options
                ],
                "marks": it.marks, "chapter_no": q.chapter_no, "tier": q.tier,
                "block_label": it.block_label, "block_attempt": it.block_attempt,
                "source_dataset": q.source_dataset, "attribution_text": q.attribution_text,
                "upstream_source_name": q.upstream_source_name,
                "content_removed": removed,
            })
        sections.append({
            "code": sec.code, "title_en": sec.title_en, "instruction_en": sec.instruction_en,
            "items_to_attempt": sec.items_to_attempt, "marks_per_item": sec.marks_per_item,
            "section_marks": sec.section_marks, "items": items,
        })

    from app.cognitive import disclosure as _cog_disclosure
    _disc = _cog_disclosure(paper.cognitive_report)
    for _sec in sections:
        _sec["cognitive_note"] = _disc["section_notes"].get(_sec["code"])

    return PaperOut(
        cognitive_report=paper.cognitive_report,
        cognitive_disclosure=_disc,
        id=paper.id, code=paper.code, title_en=paper.title_en, school_name=paper.school_name,
        variant_code=paper.variant_code, base_paper_id=paper.base_paper_id,
        chapter_filter=paper.chapter_filter,
        class_level=paper.class_level, subject=paper.subject, session_label=paper.session_label,
        duration_minutes=paper.duration_minutes, total_marks=paper.total_marks,
        watermark_text=paper.watermark_text, show_answer_key=paper.show_answer_key,
        shuffle_seed=paper.shuffle_seed,
        pattern_code=paper.pattern.code if paper.pattern else "",
        pattern_status=paper.pattern.status if paper.pattern else "",
        created_at=paper.created_at, contains_tier_a=contains_tier_a,
        contains_tier_b=bool(paper.contains_tier_b),
        tier_b_enabled=bool(paper.tier_b_enabled),
        sections=sections,
    )
