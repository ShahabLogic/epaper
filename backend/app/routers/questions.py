"""Question bank: read, create, edit, archive, duplicate, flag, and tag.

Every read goes through `QuestionRepository`, so the tenant gate and the Tier B gate
apply to all of it. The rules this router enforces on top:

  * **Reads** (list, chapters, Bloom meter, SLOs) — any school member, Student included.
  * **Writes** (create, edit, archive, restore, duplicate, flag) — Teacher and above.
  * A school may only change its **own** rows. The shared bank is read-only; a teacher
    who wants to change a shared question duplicates it into the school first, and the
    copy keeps the original licence and attribution.
  * Provenance fields (licence, source, attribution, source_type) are never editable.
  * Archiving is a soft delete: a question printed on an existing paper keeps rendering.
"""
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.invitations import audit
from app.models import Question, QuestionFlag, QuestionOption, SLO, User, question_slos
from app.schemas import MarksOverrideIn, SLOTagOut
from app.provenance import badge_for_question, badge_for_slo
from app.repository import QuestionRepository
from app.schemas import (
    BLOOM_LABELS,
    ChapterCount,
    BloomMeter,
    BloomRow,
    FlagIn,
    FlagOut,
    OptionIn,
    QuestionCreate,
    QuestionOut,
    QuestionPageOut,
    QuestionUpdate,
    SLOOut,
)
from app.security import require_member, require_teacher
from app.tenancy import TenantScope

router = APIRouter(prefix="/api/questions", tags=["questions"])

CHAPTER_TITLES = {
    1: "Physical Quantities and Measurements",
    2: "Kinematics",
    3: "Dynamics",
    4: "Turning Effect of Forces",
    5: "Gravitation",
    6: "Work and Energy",
    7: "Properties of Matter",
    8: "Thermal Properties of Matter",
    9: "Transfer of Heat",
}


@router.get("/mark-values", response_model=list[int])
def mark_values(
    scope: TenantScope = Depends(require_member),
    db: Session = Depends(get_db),
):
    """Sorted DISTINCT marks in the bank this user can see (R-66). Drives the marks filter, so the
    choices follow the bank as it grows instead of a hard-coded list. Same gate as the bank itself."""
    stmt = QuestionRepository.visible_to(scope).with_only_columns(Question.marks).distinct().order_by(Question.marks)
    return [int(m) for m in db.execute(stmt).scalars().all() if m is not None]


@router.get("", response_model=list[QuestionOut])
def list_questions(
    class_level: int = Query(9),
    subject: str = Query("Physics"),
    chapter_no: int | None = Query(None, description="Filter by chapter"),
    item_type: str | None = Query(None),
    bloom_level: int | None = Query(None, ge=1, le=6, description="Filter by Bloom level"),
    slo_code: str | None = Query(None, description="Only questions tagged with this SLO"),
    ownership: str = Query("all", pattern="^(all|mine|shared)$",
                           description="mine = this school's own rows, shared = the global bank"),
    include_archived: bool = Query(False),
    limit: int = Query(500, le=1000),
    scope: TenantScope = Depends(require_member),
    db: Session = Depends(get_db),
):
    rows = QuestionRepository.list_questions(
        scope, db, class_level=class_level, subject=subject,
        chapter_no=chapter_no, item_type=item_type, limit=limit,
        bloom_level=bloom_level, slo_code=slo_code, ownership=ownership,
        include_archived=include_archived,
    )
    counts = QuestionRepository.open_flag_counts(scope, db)
    prov, tag_items = _tag_provenance(db, [q.id for q in rows], scope.school_id)
    out = []
    for q in rows:
        item = to_out(q, scope.school_id, scope.school_name, counts.get(q.id, 0))
        item.slo_sources = prov.get(q.id, [])
        item.slo_tags = tag_items.get(q.id, [])
        out.append(item)
    return out


@router.get("/page", response_model=QuestionPageOut)
def list_questions_page(
    class_level: int = Query(9),
    subject: str = Query("Physics"),
    chapter_no: int | None = Query(None),
    item_type: str | None = Query(None),
    bloom_level: int | None = Query(None, ge=1, le=6),
    slo_code: str | None = Query(None),
    ownership: str = Query("all", pattern="^(all|mine|shared)$"),
    include_archived: bool = Query(False),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    marks: list[int] | None = Query(None, description="Phase D: marks checkboxes, e.g. marks=1&marks=5"),
    item_types: list[str] | None = Query(None),
    source_types: list[str] | None = Query(None, description="authored | past_paper | model_paper | dataset | textbook_extract | ai_generated | imported"),
    board: str | None = Query(None, max_length=60),
    year: int | None = Query(None, ge=1990, le=2100),
    topic: str | None = Query(None, max_length=120),
    include_past: bool = Query(True, description="Phase D checkbox: show past_paper rows"),
    include_model: bool = Query(True, description="Phase D checkbox: show model_paper rows"),
    scope: TenantScope = Depends(require_member),
    db: Session = Depends(get_db),
):
    """One page of the bank plus the total for the WHOLE filtered set (D-13).

    The total is computed server-side by the same filter builder as the rows, so the
    pager, the count in the header and the page itself cannot disagree. Filters are
    applied before the page is cut: page 2 of "Ch 3 · MCQ" is page 2 of Ch 3 MCQs.
    """
    filters = dict(
        class_level=class_level, subject=subject, chapter_no=chapter_no,
        item_type=item_type, bloom_level=bloom_level, slo_code=slo_code,
        ownership=ownership, include_archived=include_archived,
        marks=marks, item_types=item_types, source_types=source_types,
        board=board, year=year, topic=topic, include_past=include_past, include_model=include_model,
    )
    total = QuestionRepository.count_filtered(scope, db, **filters)
    rows = QuestionRepository.list_questions(
        scope, db, limit=limit, offset=offset, **filters,
    )
    counts = QuestionRepository.open_flag_counts(scope, db)
    prov, tag_items = _tag_provenance(db, [q.id for q in rows], scope.school_id)
    items = []
    for q in rows:
        item = to_out(q, scope.school_id, scope.school_name, counts.get(q.id, 0))
        item.slo_sources = prov.get(q.id, [])
        item.slo_tags = tag_items.get(q.id, [])
        items.append(item)
    return QuestionPageOut(items=items, total=total, offset=offset, limit=limit)


_SOURCE_ORDER = ("board", "authored", "school_certified", "inferred")


def _tag_provenance(db: Session, question_ids: list[int], school_id: int | None):
    """Tag provenance as one school sees it (Package B, Slice 8).

    Returns (sources, tags):
      sources[qid] -> sorted distinct effective sources, e.g. ["authored", "inferred"]
      tags[qid]    -> [{slo_id, code, source, base_source}] for the tag badges and the
                      Certify / Decertify controls. `source` is the school's view.
    Separate from the question's own provenance, which the badge already shows.
    """
    from app.slo_certification import tags_for_questions

    per = tags_for_questions(db, question_ids, school_id)
    sources: dict[int, list[str]] = {}
    tags: dict[int, list[dict]] = {}
    for qid, rows in per.items():
        if not rows:
            continue
        sources[qid] = sorted({eff for _, _, eff, _ in rows}, key=_SOURCE_ORDER.index)
        tags[qid] = [SLOTagOut(slo_id=sid, code=code, source=eff, base_source=base)
                     for code, base, eff, sid in rows]
    return sources, tags


@router.get("/subjects", response_model=list[str])
def subject_list(
    class_level: int = Query(9, ge=1, le=12),
    scope: TenantScope = Depends(require_member),
    db: Session = Depends(get_db),
):
    """Subjects that have visible questions in this class. Classes with none return []."""
    return QuestionRepository.subjects(scope, db, class_level=class_level)


@router.get("/topics", response_model=list[str])
def topic_list(
    class_level: int = Query(9, ge=1, le=12),
    subject: str = Query(..., min_length=1, max_length=80),
    chapter_no: int | None = Query(None),
    scope: TenantScope = Depends(require_member),
    db: Session = Depends(get_db),
):
    """Topics for the topic dropdown. Passing chapter_no narrows the list (the cascade)."""
    return QuestionRepository.topics(
        scope, db, class_level=class_level, subject=subject, chapter_no=chapter_no,
    )


@router.get("/chapters", response_model=list[ChapterCount])
def chapter_counts(
    class_level: int = Query(9),
    subject: str = Query("Physics"),
    scope: TenantScope = Depends(require_member),
    db: Session = Depends(get_db),
):
    return [
        ChapterCount(chapter_no=c, chapter_title=CHAPTER_TITLES.get(c, f"Chapter {c}"), count=n)
        for c, n in QuestionRepository.chapter_counts(
            scope, db, class_level=class_level, subject=subject
        )
    ]


def to_out(q, scope_school_id: int | None = None, school_name: str | None = None,
           open_flags: int = 0) -> QuestionOut:
    """Serialize one question for the API.

    Public, because the badge is not optional decoration — it is how a teacher knows
    whether an item is board-sourced, imported, AI-generated or quarantined. Every
    router that returns a question must go through this function rather than building a
    `QuestionOut` by hand, or it will silently drop the badge.
    """
    return QuestionOut(
        id=q.id, code=q.code, class_level=q.class_level, subject=q.subject,
        chapter_no=q.chapter_no, chapter_title=CHAPTER_TITLES.get(q.chapter_no),
        item_type=q.item_type, language=q.language, difficulty=q.difficulty,
        bloom_level=q.bloom_level, marks=q.marks, stem_en=q.stem_en, stem_ur=q.stem_ur,
        answer_en=q.answer_en,
        options=[{"label": o.label, "text": o.text, "is_correct": o.is_correct} for o in q.options],
        source_dataset=q.source_dataset, source_url=q.source_url, license=q.license,
        license_url=q.license_url, attribution_text=q.attribution_text,
        ingested_at=q.ingested_at, source_type=q.source_type, tier=q.tier, status=q.status,
        upstream_source_name=q.upstream_source_name, board=q.board, year=q.year,
        session=q.session, tags=q.tags,
        badge=badge_for_question(q, school_name),
        school_id=q.school_id,
        editable=q.school_id is not None and q.school_id == scope_school_id,
        archived=bool(q.archived_at),
        open_flags=open_flags,
        slo_ids=[s.id for s in q.slos],
        slo_codes=[s.code for s in q.slos],
    )


# ---------------------------------------------------------------------------
# Slice 4: Bloom meter, SLOs, CRUD, flags
# ---------------------------------------------------------------------------
BOARD_MIX = {                      # BISE Attock ToS, Table 2 (MCQs)
    "knowledge": 3, "understanding": 7, "application": 2,
}
BOARD_MIX_SOURCE = (
    "BISE Attock Table of Specifications, Physics 9 — Table 2 (cognitive level of "
    "items): MCQs 12 = 3 knowledge (25%), 7 understanding (58%), 2 application (17%)."
)
#: how each Bloom level maps onto the board's three cognitive groups
BLOOM_COGNITIVE = {1: "knowledge", 2: "understanding", 3: "application",
                   4: "application", 5: "application", 6: "application"}


def _apply_slos(scope: TenantScope, db: Session, q, slo_ids: list[int]) -> None:
    """Tag a question. Only SLOs of the question's own class/subject can be attached."""
    if not slo_ids:
        q.slos = []
        return
    allowed = db.execute(
        select(SLO).where(
            SLO.id.in_(slo_ids),
            SLO.class_level == q.class_level,
            SLO.subject == q.subject,
            SLO.status == "approved",
        )
    ).scalars().all()
    if len(allowed) != len(set(slo_ids)):
        raise HTTPException(400, "One or more SLOs are unknown or belong to another subject")
    q.slos = list(allowed)


def _apply_options(q, options: list) -> None:
    if options is None:
        return
    q.options.clear()
    for i, opt in enumerate(options):
        if not opt.text.strip():
            continue
        q.options.append(
            QuestionOption(
                label=(opt.label or "ABCD"[i])[:2], text=opt.text.strip(),
                is_correct=bool(opt.is_correct), sort_order=i,
            )
        )


@router.get("/bloom", response_model=BloomMeter)
def bloom_meter(
    class_level: int = Query(9),
    subject: str = Query("Physics"),
    item_type: str | None = Query(None),
    chapter_no: int | None = Query(None),
    slo_code: str | None = Query(None),
    bloom_level: int | None = Query(None, ge=1, le=6),
    ownership: str = Query("all", pattern="^(all|mine|shared)$"),
    scope: TenantScope = Depends(require_member),
    db: Session = Depends(get_db),
):
    """The Bloom meter.

    Shows where this bank actually sits on the revised Bloom scale — and, because we
    hold the board's own Table of Specifications, what the board prescribes for the
    cognitive mix. A meter that only drew a bar chart would be decoration; the point is
    the comparison.
    """
    dist = QuestionRepository.bloom_distribution(
        scope, db, class_level=class_level, subject=subject, item_type=item_type,
        chapter_no=chapter_no, ownership=ownership, slo_code=slo_code, bloom_level=bloom_level,
    )
    total = sum(dist.values())
    rows: list[BloomRow] = []
    for level in range(1, 7):
        n = dist.get(level, 0)
        rows.append(BloomRow(
            level=level, label=BLOOM_LABELS[level],
            cognitive_level=BLOOM_COGNITIVE[level], count=n,
            share=round(n / total, 3) if total else 0.0,
        ))

    # compare our share at each board cognitive level against the board's prescribed mix
    board_total = sum(BOARD_MIX.values())
    ours = {"knowledge": 0, "understanding": 0, "application": 0}
    for row in rows:
        ours[row.cognitive_level] += row.count
    drift = {
        level: {
            "board_share": round(share / board_total, 3),
            "bank_share": round(ours[level] / total, 3) if total else 0.0,
            "delta": round((ours[level] / total if total else 0) - share / board_total, 3),
        }
        for level, share in BOARD_MIX.items()
    }
    worst = max(drift.items(), key=lambda kv: abs(kv[1]["delta"]))
    if total == 0:
        verdict = "The bank is empty for this filter."
    elif abs(worst[1]["delta"]) <= 0.10:
        verdict = (
            f"Close to the board's cognitive mix (largest gap: {worst[0]} "
            f"{worst[1]['delta']:+.0%})."
        )
    else:
        direction = "over-represented" if worst[1]["delta"] > 0 else "under-represented"
        verdict = (
            f"{worst[0].capitalize()} is {direction} by {abs(worst[1]['delta']):.0%} "
            f"against the board's Table 2 mix — the bank needs rebalancing."
        )

    return BloomMeter(
        class_level=class_level, subject=subject, total=total, rows=rows,
        board_target={k: v for k, v in BOARD_MIX.items()},
        board_target_source=BOARD_MIX_SOURCE, verdict=verdict,
    )


@router.get("/slos", response_model=list[SLOOut])
def list_slos(
    class_level: int = Query(9),
    subject: str = Query("Physics"),
    chapter_no: int | None = Query(None),
    scope: TenantScope = Depends(require_member),
    db: Session = Depends(get_db),
):
    stmt = select(SLO).where(
        SLO.class_level == class_level, SLO.subject == subject, SLO.status == "approved"
    )
    if chapter_no is not None:
        stmt = stmt.where(SLO.chapter_no == chapter_no)
    slos = db.execute(stmt.order_by(SLO.chapter_no, SLO.code)).scalars().all()
    return [
        SLOOut(
            id=s.id, code=s.code, class_level=s.class_level, subject=s.subject,
            chapter_no=s.chapter_no, chapter_title=CHAPTER_TITLES.get(s.chapter_no),
            text_en=s.text_en, text_ur=s.text_ur, cognitive_level=s.cognitive_level,
            source_dataset=s.source_dataset, attribution_text=s.attribution_text,
            badge=badge_for_slo(s),
        )
        for s in slos
    ]


@router.get("/slo-coverage")
def slo_coverage(
    class_level: int = Query(9),
    subject: str = Query("Physics"),
    item_type: str | None = Query(None),
    chapter_no: int | None = Query(None),
    slo_code: str | None = Query(None),
    bloom_level: int | None = Query(None, ge=1, le=6),
    ownership: str = Query("all", pattern="^(all|mine|shared)$"),
    scope: TenantScope = Depends(require_member),
    db: Session = Depends(get_db),
):
    """Which SLOs the bank actually covers, and which it does not, over the filtered set."""
    all_slos = db.execute(
        select(SLO).where(
            SLO.class_level == class_level, SLO.subject == subject, SLO.status == "approved"
        ).order_by(SLO.chapter_no, SLO.code)
    ).scalars().all()
    counts = QuestionRepository.slo_coverage(
        scope, db, class_level=class_level, subject=subject, item_type=item_type,
        chapter_no=chapter_no, ownership=ownership, slo_code=slo_code, bloom_level=bloom_level,
    )
    items = [
        {
            "id": s.id, "code": s.code, "chapter_no": s.chapter_no,
            "cognitive_level": s.cognitive_level, "text_en": s.text_en,
            "questions": counts.get(s.id, {}).get("questions", 0),
        }
        for s in all_slos
    ]
    covered = [i for i in items if i["questions"] > 0]
    return {
        "total_slos": len(items),
        "covered": len(covered),
        "uncovered": len(items) - len(covered),
        "items": items,
    }


@router.post("", response_model=QuestionOut, status_code=201)
def create_question(
    payload: QuestionCreate,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Author a new question for this school."""
    values = payload.model_dump(exclude={"options", "slo_ids"})
    values["code"] = f"Q-{scope.school_id}-{secrets.token_hex(3).upper()}"
    q = QuestionRepository.create(scope, db, values=values, user_id=scope.user_id)
    _apply_options(q, payload.options)
    _apply_slos(scope, db, q, payload.slo_ids)
    audit(db, action="question.created", school_id=scope.school_id,
          actor=db.get(User, scope.user_id), entity="question", entity_id=q.code)
    db.commit()
    db.refresh(q)
    return to_out(q, scope.school_id, scope.school_name)


@router.get("/{question_id}/similar")
def similar_questions(
    question_id: int,
    scope: TenantScope = Depends(require_member),
    db: Session = Depends(get_db),
):
    """Near-duplicates (risk register D-02) — used by the editor and the review queue."""
    q = QuestionRepository.get_scoped(scope, db, question_id)
    pairs = QuestionRepository.similar(scope, db, question=q)
    return [
        {
            "id": other.id, "code": other.code, "similarity": score,
            "stem": other.stem_ur or other.stem_en,
            "chapter_no": other.chapter_no, "status": other.status,
        }
        for other, score in pairs
    ]


@router.patch("/{question_id}", response_model=QuestionOut)
def update_question(
    question_id: int,
    payload: QuestionUpdate,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Edit a question this school owns. Shared-bank rows answer 409 with a next step.

    Changing class or subject can orphan the question's SLO tags (an SLO belongs to one
    subject). The change is then REFUSED with 409 and the stale tags listed. Repeating the
    request with drop_stale_slos=true confirms the drop, and the drop is audited. Nothing is
    dropped silently.
    """
    changes = payload.model_dump(
        exclude_unset=True, exclude={"options", "slo_ids", "drop_stale_slos"})
    old = db.get(Question, question_id)
    stale = []
    old_subject = old.subject if old is not None else None  # captured before update
    if old is not None and payload.slo_ids is None:
        new_class = changes.get("class_level", old.class_level)
        new_subject = changes.get("subject", old.subject)
        if (new_class, new_subject) != (old.class_level, old.subject):
            stale = [s for s in old.slos
                     if s.class_level != new_class or s.subject != new_subject]
    if stale and not payload.drop_stale_slos:
        codes = sorted(s.code for s in stale)
        raise HTTPException(409, detail={
            "message": (f"This question carries {len(stale)} SLO tag"
                        f"{'s' if len(stale) != 1 else ''} for {old.subject}. Change subject "
                        "will orphan them. Confirm to drop: PATCH again with "
                        "drop_stale_slos=true."),
            "stale_slo_codes": codes,
            "stale_for_subject": old.subject,
        })
    q = QuestionRepository.update(
        scope, db, question_id=question_id, changes=changes, user_id=scope.user_id
    )
    if payload.options is not None:
        _apply_options(q, payload.options)
    if payload.slo_ids is not None:
        _apply_slos(scope, db, q, payload.slo_ids)
    if stale:
        dropped_ids = {s.id for s in stale}
        dropped_codes = sorted(s.code for s in stale)
        q.slos = [s for s in q.slos if s.id not in dropped_ids]
        audit(db, action="question.slo_tags_dropped", school_id=scope.school_id,
              actor=db.get(User, scope.user_id), entity="question", entity_id=q.code,
              detail={"codes": dropped_codes, "from_subject": old_subject,
                      "to_subject": q.subject})
    audit(db, action="question.updated", school_id=scope.school_id,
          actor=db.get(User, scope.user_id), entity="question",
          entity_id=q.code, detail={"fields": sorted(changes)})
    db.commit()
    db.refresh(q)
    return to_out(q, scope.school_id, scope.school_name)


@router.delete("/{question_id}")
def archive_question(
    question_id: int,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Soft delete. Papers already generated keep printing this question."""
    q = QuestionRepository.archive(
        scope, db, question_id=question_id, user_id=scope.user_id
    )
    audit(db, action="question.archived", school_id=scope.school_id,
          actor=db.get(User, scope.user_id), entity="question", entity_id=q.code)
    db.commit()
    return {"archived": True, "code": q.code,
            "note": "Existing papers still print it; it no longer appears in the bank or new papers."}


@router.post("/{question_id}/restore", response_model=QuestionOut)
def restore_question(
    question_id: int,
    body: MarksOverrideIn | None = None,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    q = QuestionRepository.restore(
        scope, db, question_id=question_id, user_id=scope.user_id,
        marks_override_reason=(body.marks_override_reason if body else None),
    )
    audit(db, action="question.restored", school_id=scope.school_id,
          actor=db.get(User, scope.user_id), entity="question", entity_id=q.code)
    db.commit()
    db.refresh(q)
    return to_out(q, scope.school_id, scope.school_name)


@router.post("/{question_id}/duplicate", response_model=QuestionOut, status_code=201)
def duplicate_question(
    question_id: int,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Copy a shared-bank question into this school so it becomes editable.

    The copy keeps the original's licence and attribution: re-typing it does not make
    it ours.
    """
    copy = QuestionRepository.duplicate_to_school(
        scope, db, question_id=question_id, user_id=scope.user_id
    )
    audit(db, action="question.duplicated", school_id=scope.school_id,
          actor=db.get(User, scope.user_id), entity="question", entity_id=copy.code,
          detail={"from": question_id})
    db.commit()
    db.refresh(copy)
    return to_out(copy, scope.school_id, scope.school_name)


FLAG_REASONS = ["wrong_answer", "typo", "off_syllabus", "duplicate", "unclear",
                "inappropriate", "out_of_date", "other"]


@router.post("/{question_id}/flag", response_model=FlagOut, status_code=201)
def flag_question(
    question_id: int,
    payload: FlagIn,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Report a problem with a question — including one from the shared bank.

    The flag goes to this school's reviewer. While it is open, the question is held out
    of new papers for this school.
    """
    flag = QuestionRepository.flag(
        scope, db, question_id=question_id, user_id=scope.user_id,
        reason=payload.reason, comment=payload.comment,
    )
    audit(db, action="question.flagged", school_id=scope.school_id,
          actor=db.get(User, scope.user_id), entity="question_flag",
          entity_id=str(flag.id), detail={"reason": payload.reason})
    db.commit()
    db.refresh(flag)
    return _flag_out(scope, db, flag)


@router.get("/{question_id}/flags", response_model=list[FlagOut])
def question_flags(
    question_id: int,
    scope: TenantScope = Depends(require_member),
    db: Session = Depends(get_db),
):
    q = QuestionRepository.get_scoped(scope, db, question_id)
    rows = db.execute(
        select(QuestionFlag).where(
            QuestionFlag.question_id == q.id, QuestionFlag.school_id == scope.school_id
        ).order_by(QuestionFlag.created_at.desc())
    ).scalars().all()
    return [_flag_out(scope, db, f) for f in rows]


def _flag_out(scope: TenantScope, db: Session, f: QuestionFlag) -> FlagOut:
    return FlagOut(
        id=f.id, question_id=f.question_id, question_code=f.question.code,
        reason=f.reason, comment=f.comment, status=f.status,
        resolution=f.resolution, resolution_note=f.resolution_note,
        reported_by=f.reporter.email if f.reporter else None,
        resolved_by=f.resolver.email if f.resolver else None,
        created_at=f.created_at, resolved_at=f.resolved_at,
    )
