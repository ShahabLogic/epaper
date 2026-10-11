"""Repositories — the only place that reads or writes content rows.

Two gates live here, each expressed exactly once:

  1. **Tier A/B visibility** (`QuestionRepository.visible_to`): a quarantined row is
     invisible unless the school has flipped `enable_tier_b_pool`.
  2. **Tenant isolation** (`scoped_clause` + the `scope` first argument on every
     method): global rows (`school_id IS NULL`) are shared; a school's own rows are
     visible only to that school.

Because `scope` is a required positional argument of type `TenantScope`, and a
`TenantScope` cannot be constructed for a SuperAdmin, there is no call site that can
read school content without naming the school. That is the structural guarantee the
cross-tenant test at the bottom of the suite verifies behaviourally.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Iterable, Optional, Sequence

from sqlalchemy import Select, func, or_, select, delete
from sqlalchemy.orm import Session, selectinload

from app.models import (
    BoardPattern,
    Paper,
    PaperQuestion,
    PaperSection,
    Question,
    QuestionFlag,
    QuestionOption,
    SLO,
    School,
    User,
    question_slos,
)
from app import marks_guard
from app.tenancy import TenantScope, assert_same_school, scoped_clause


def _now():
    return datetime.now(timezone.utc)


def _open_flag_ids(scope: TenantScope, db: Session) -> Select:
    """Ids with an unresolved flag in this school. Used to keep them out of new papers."""
    return select(QuestionFlag.question_id).where(
        QuestionFlag.school_id == scope.school_id, QuestionFlag.status == "open"
    )


def stem_tokens(text: str) -> set[str]:
    """Word tokens of a stem, for near-duplicate scoring.

    Unicode word characters, not [a-z0-9]: the Tier A stems are Urdu, and an ASCII-only pattern gave them an
    empty token set, so 40 of the 50 were never compared (D-02 defect, found in Slice 7).
    """
    return {t for t in re.findall(r"\w+", (text or "").lower()) if len(t) > 2}


class QuestionRepository:
    """Every question read in the application goes through here."""

    # ---------- the gate ----------
    @staticmethod
    def visible_to(scope: TenantScope, *, include_archived: bool = False) -> Select:
        """Base SELECT with BOTH gates already applied: tenant + Tier B.

        This is the only place either rule is expressed.
        """
        stmt = select(Question).where(
            # tenant gate: global bank OR this school's own rows
            scoped_clause(Question.school_id, scope, include_global=True)
        )
        if not scope.may_read_tier_b:
            # Tier B is quarantined unless the school has accepted the liability
            # disclaimer, and even then a Student never sees it.
            stmt = stmt.where(Question.status != "quarantined")
        if not include_archived:
            # soft delete: an archived question stays in the database (papers already
            # generated still print it) but leaves the bank and the draw
            stmt = stmt.where(Question.status != "archived")
        # Slice 6: an AI-generated item is born a draft and stays out of the bank and
        # out of every draw until a human approves it. This is the ONE place that rule
        # is expressed — see `ai_drafts()` for the single deliberate exception, which
        # is the review queue and nothing else. There is no flag that disables this.
        stmt = stmt.where(Question.status != "draft")
        # Slice 2.5: a purged question is withdrawn at a rights-holder's request. It
        # is gone from the bank and from every draw — but the ROW stays, because
        # papers already generated reference it and the audit trail needs it. This
        # gate is what makes "removed" true without deleting anything.
        stmt = stmt.where(Question.purged_at.is_(None))
        return stmt

    # ---------- writability ----------
    @staticmethod
    def is_editable(scope: TenantScope, q: Question) -> bool:
        """Only a school may change its OWN rows. The shared bank is read-only:
        a teacher who wants to change a shared question duplicates it first."""
        return q.school_id is not None and int(q.school_id) == int(scope.school_id)

    # ---------- read helpers ----------
    @classmethod
    def _filtered(
        cls,
        scope: TenantScope,
        *,
        class_level: Optional[int] = None,
        subject: Optional[str] = None,
        chapter_no: Optional[int] = None,
        item_type: Optional[str] = None,
        bloom_level: Optional[int] = None,
        slo_code: Optional[str] = None,
        ownership: str = "all",
        include_archived: bool = False,
        marks: Optional[list] = None,
        item_types: Optional[list] = None,
        source_types: Optional[list] = None,
        board: Optional[str] = None,
        year: Optional[int] = None,
        topic: Optional[str] = None,
        include_past: bool = True,
        include_model: bool = True,
    ) -> Select:
        """The bank's filters, once. Both the page and its total are built from this, so
        the number on the pager can never disagree with the rows behind it (D-13).

        Phase D adds server-side marks, item type (several), source type (several), board,
        year and topic. Every one is an AND across filters; a list is an OR within itself."""
        stmt = cls.visible_to(scope, include_archived=include_archived)
        if marks:
            stmt = stmt.where(Question.marks.in_([int(m) for m in marks]))
        if item_types:
            stmt = stmt.where(Question.item_type.in_(list(item_types)))
        if source_types:
            stmt = stmt.where(Question.source_type.in_(list(source_types)))
        # The UI's include-past / include-model checkboxes (default on). Unticking one hides that
        # source type; rows with no source type are never hidden by these.
        hidden = [t for t, on in (("past_paper", include_past), ("model_paper", include_model)) if not on]
        if hidden:
            stmt = stmt.where(or_(Question.source_type.is_(None), Question.source_type.notin_(hidden)))
        if board is not None:
            stmt = stmt.where(Question.board == board)
        if year is not None:
            stmt = stmt.where(Question.year == year)
        if topic is not None:
            stmt = stmt.where(Question.topic == topic)
        if class_level is not None:
            stmt = stmt.where(Question.class_level == class_level)
        if subject is not None:
            stmt = stmt.where(Question.subject == subject)
        if chapter_no is not None:
            stmt = stmt.where(Question.chapter_no == chapter_no)
        if item_type is not None:
            stmt = stmt.where(Question.item_type == item_type)
        if bloom_level is not None:
            stmt = stmt.where(Question.bloom_level == bloom_level)
        if ownership == "mine":
            stmt = stmt.where(Question.school_id == scope.school_id)
        elif ownership == "shared":
            stmt = stmt.where(Question.school_id.is_(None))
        if slo_code:
            stmt = stmt.where(
                Question.id.in_(
                    select(question_slos.c.question_id)
                    .join(SLO, SLO.id == question_slos.c.slo_id)
                    .where(SLO.code == slo_code)
                )
            )
        return stmt

    @classmethod
    def list_questions(
        cls,
        scope: TenantScope,
        db: Session,
        *,
        limit: int = 500,
        offset: int = 0,
        **filters,
    ) -> Sequence[Question]:
        stmt = (
            cls._filtered(scope, **filters)
            .options(selectinload(Question.options), selectinload(Question.slos))
            .order_by(Question.chapter_no, Question.item_type, Question.code)
            .limit(limit)
            .offset(offset)
        )
        return db.execute(stmt).scalars().all()

    @classmethod
    def count_filtered(cls, scope: TenantScope, db: Session, **filters) -> int:
        """Rows matching the filters over the WHOLE bank — not the visible page (D-13)."""
        inner = cls._filtered(scope, **filters).with_only_columns(Question.id).subquery()
        return int(db.execute(select(func.count()).select_from(inner)).scalar_one())

    @classmethod
    def count(cls, scope: TenantScope, db: Session, **filters) -> int:
        stmt = cls.visible_to(scope)
        if (cl := filters.get("class_level")) is not None:
            stmt = stmt.where(Question.class_level == cl)
        if (s := filters.get("subject")) is not None:
            stmt = stmt.where(Question.subject == s)
        if (it := filters.get("item_type")) is not None:
            stmt = stmt.where(Question.item_type == it)
        inner = stmt.with_only_columns(Question.id).subquery()
        return int(db.execute(select(func.count()).select_from(inner)).scalar_one())

    @classmethod
    def subjects(cls, scope: TenantScope, db: Session, *, class_level: int) -> list[str]:
        """Subjects with at least one visible row in one class (drives the subject selector)."""
        stmt = (
            cls.visible_to(scope).where(Question.class_level == class_level)
            .with_only_columns(Question.subject).group_by(Question.subject)
            .order_by(Question.subject)
        )
        return [s for (s,) in db.execute(stmt).all() if s]

    @classmethod
    def topics(cls, scope: TenantScope, db: Session, *, class_level: int, subject: str,
               chapter_no: int | None = None) -> list[str]:
        """Distinct topics in a class and subject, optionally within one chapter (cascades)."""
        stmt = cls.visible_to(scope).where(
            Question.class_level == class_level, Question.subject == subject,
            Question.topic.is_not(None), Question.topic != "",
        )
        if chapter_no is not None:
            stmt = stmt.where(Question.chapter_no == chapter_no)
        stmt = (
            stmt.with_only_columns(Question.topic).group_by(Question.topic)
            .order_by(Question.topic)
        )
        return [t for (t,) in db.execute(stmt).all()]

    @classmethod
    def chapter_counts(
        cls, scope: TenantScope, db: Session, *, class_level: int, subject: str
    ) -> list[tuple[int, int]]:
        stmt = cls.visible_to(scope).where(
            Question.class_level == class_level, Question.subject == subject
        )
        stmt = (
            stmt.with_only_columns(Question.chapter_no, func.count(Question.id))
            .group_by(Question.chapter_no)
            .order_by(Question.chapter_no)
        )
        return [(int(c), int(n)) for c, n in db.execute(stmt).all()]

    @classmethod
    def candidates(
        cls,
        scope: TenantScope,
        db: Session,
        *,
        class_level: int,
        subject: str,
        item_type: str,
        chapters: Optional[Iterable[int]] = None,
    ) -> list[Question]:
        """Pool the generator draws from. Same gate — a quarantined question can
        never reach a paper while Tier B is OFF, and another school's question can
        never reach it at all."""
        stmt = cls.visible_to(scope).where(
            Question.class_level == class_level,
            Question.subject == subject,
            Question.item_type == item_type,
            # An OPEN flag means a teacher believes this item is wrong. It stays out of
            # new papers until a reviewer resolves the flag — the whole point of asking.
            ~Question.id.in_(_open_flag_ids(scope, db)),
        )
        if chapters:
            stmt = stmt.where(Question.chapter_no.in_(list(chapters)))
        stmt = stmt.options(selectinload(Question.options)).order_by(Question.id)
        return list(db.execute(stmt).scalars().all())

    @classmethod
    def ai_drafts(
        cls,
        scope: TenantScope,
        db: Session,
        *,
        generation_id: int | None = None,
        limit: int = 200,
    ) -> list[Question]:
        """The AI review queue — the ONLY way a draft is ever visible.

        Drafts are excluded everywhere else by `visible_to`. This method is the
        deliberate exception, and it is tenant-scoped like everything else: a school
        sees its own drafts and no one else's.
        """
        stmt = (
            select(Question)
            .where(
                scoped_clause(Question.school_id, scope, include_global=False),
                Question.status == "draft",
            )
            .options(selectinload(Question.options), selectinload(Question.slos))
        )
        if generation_id is not None:
            stmt = stmt.where(Question.ai_generation_id == generation_id)
        stmt = stmt.order_by(Question.id.desc()).limit(limit)
        return list(db.execute(stmt).scalars().all())

    @classmethod
    def approve_ai_draft(
        cls, scope: TenantScope, db: Session, *, question_id: int, user_id: int,
        marks_override_reason: str | None = None,
    ) -> Question:
        """Promote a draft into the bank. This is the moment it becomes usable.

        Deliberately does NOT touch provenance: the row keeps `source_type='ai'` and
        therefore keeps the `[AI-generated · unverified]` badge for the rest of its
        life. Approving means "a human read this and stands behind it", not "this is
        now a board question".
        """
        q = cls._get_draft(scope, db, question_id)
        # R-66: marks that disagree with the governing pattern block approval (409) until overridden.
        marks_guard.block_and_persist(db, q, marks_override_reason)
        q.status = "approved"
        q.updated_at = _now()
        db.commit()
        return q

    @classmethod
    def reject_ai_draft(cls, scope: TenantScope, db: Session, *, question_id: int) -> Question:
        """Throw a draft away. Nothing can resurrect it, and nothing needs to: a
        rejected draft was never in the bank and never reached a paper."""
        q = cls._get_draft(scope, db, question_id)
        db.delete(q)
        db.commit()
        return q

    @staticmethod
    def _get_draft(scope: TenantScope, db: Session, question_id: int) -> Question:
        """Fetch a draft by id, tenant-scoped, 404 if it is not one.

        Cross-school or non-draft ids return 404 rather than 403 — the app never
        confirms that another school's row exists.
        """
        from fastapi import HTTPException, status as _s

        q = db.execute(
            select(Question)
            .where(
                scoped_clause(Question.school_id, scope, include_global=False),
                Question.id == question_id,
                Question.status == "draft",
            )
            .options(selectinload(Question.options))
        ).scalars().first()
        if q is None:
            raise HTTPException(_s.HTTP_404_NOT_FOUND, "AI draft not found")
        return q

    @classmethod
    def get_scoped(cls, scope: TenantScope, db: Session, question_id: int) -> Question:
        """Fetch by id — safe, because the WHERE clause carries the tenant gate."""
        stmt = cls.visible_to(scope, include_archived=True).where(Question.id == question_id)
        q = db.execute(stmt.options(selectinload(Question.slos))).scalars().first()
        if q is None:
            from fastapi import HTTPException, status as _s

            raise HTTPException(_s.HTTP_404_NOT_FOUND, "Question not found")
        return q


    # ---------- Slice 4: create / edit / archive / duplicate ----------
    #: The fields a school may change on its own rows. Provenance is deliberately NOT
    #: here: licence, attribution and source_type are set by the ingestion path and are
    #: never rewritten by an edit, so a teacher cannot licence-wash a row.
    EDITABLE_FIELDS = (
        "class_level", "subject", "chapter_no", "item_type", "language", "difficulty",
        "bloom_level", "marks", "stem_en", "stem_ur", "answer_en", "answer_ur",
        "board", "year", "session", "tags",
    )

    @classmethod
    def create(
        cls, scope: TenantScope, db: Session, *, values: dict, user_id: int
    ) -> Question:
        """Create a school-owned question. Global rows are never created this way."""
        now = datetime.now(timezone.utc)
        override_reason = values.pop("marks_override_reason", None)
        q = Question(
            code=values.pop("code"),
            school_id=scope.school_id,       # always the caller's school
            created_by_user_id=user_id,
            source_dataset=f"Authored — {scope.school_name or 'school'}",
            source_url=None,
            license="original",
            license_url=None,
            attribution_text=f"Written by user {user_id} at {scope.school_name} on {now.date()}",
            ingested_at=now.isoformat(timespec="seconds"),
            source_type="authored",
            status="approved",
            tier="C",
            **{k: v for k, v in values.items() if k in cls.EDITABLE_FIELDS},
        )
        # R-66: this row is born approved, so it passes the same marks gate as an approval.
        marks_guard.assert_approvable(q, override_reason)
        db.add(q)
        db.flush()
        return q

    @classmethod
    def update(
        cls, scope: TenantScope, db: Session, *, question_id: int, changes: dict, user_id: int
    ) -> Question:
        q = cls.get_editable(scope, db, question_id)
        for key, value in changes.items():
            if key in cls.EDITABLE_FIELDS:
                setattr(q, key, value)
        q.updated_at = datetime.now(timezone.utc)
        marks_guard.refresh(q)   # R-66: keep the marks flag honest after an edit (edits are not blocked)
        db.flush()
        return q

    @classmethod
    def get_editable(cls, scope: TenantScope, db: Session, question_id: int) -> Question:
        """Fetch a row this school is allowed to change.

        404 if it is not visible at all; 409 with an actionable message if it is visible
        but shared — the caller is told to duplicate it rather than being silently denied.
        """
        from fastapi import HTTPException, status as _s

        q = cls.get_scoped(scope, db, question_id)
        if not cls.is_editable(scope, q):
            raise HTTPException(
                _s.HTTP_409_CONFLICT,
                "This question belongs to the shared bank. Duplicate it into your school "
                "to make changes.",
            )
        return q

    @classmethod
    def archive(cls, scope: TenantScope, db: Session, *, question_id: int, user_id: int) -> Question:
        """Soft delete. Rows on already-generated papers keep rendering."""
        q = cls.get_editable(scope, db, question_id)
        q.status = "archived"
        q.archived_at = datetime.now(timezone.utc)
        q.updated_at = q.archived_at
        db.flush()
        return q

    @classmethod
    def restore(cls, scope: TenantScope, db: Session, *, question_id: int, user_id: int,
                marks_override_reason: str | None = None) -> Question:
        q = cls.get_scoped(scope, db, question_id)
        if not cls.is_editable(scope, q):
            from fastapi import HTTPException, status as _s

            raise HTTPException(_s.HTTP_409_CONFLICT, "Only your school's own questions can be restored")
        # R-66: restoring to approved is an approval, so the same marks gate applies.
        marks_guard.block_and_persist(db, q, marks_override_reason)
        q.status = "approved"
        q.archived_at = None
        q.updated_at = datetime.now(timezone.utc)
        db.flush()
        return q

    @classmethod
    def duplicate_to_school(
        cls, scope: TenantScope, db: Session, *, question_id: int, user_id: int
    ) -> Question:
        """Copy a shared-bank question into this school so it can be edited.

        The copy KEEPS the original's licence, attribution and source_type: a derived
        work does not become licence-free because someone re-typed it.
        """
        src = cls.get_scoped(scope, db, question_id)
        base = f"CP-{scope.school_id}-{src.code}"
        code, n = base, 1
        while db.execute(select(Question.id).where(Question.code == code)).first():
            n += 1
            code = f"{base}({n})"
        now = datetime.now(timezone.utc)
        copy = Question(
            code=code, school_id=scope.school_id, created_by_user_id=user_id,
            class_level=src.class_level, subject=src.subject, chapter_no=src.chapter_no,
            item_type=src.item_type, language=src.language, difficulty=src.difficulty,
            bloom_level=src.bloom_level, marks=src.marks,
            stem_en=src.stem_en, stem_ur=src.stem_ur,
            answer_en=src.answer_en, answer_ur=src.answer_ur,
            source_dataset=src.source_dataset, source_url=src.source_url,
            license=src.license, license_url=src.license_url,
            attribution_text=(
                f"Adapted from {src.code} ({src.source_dataset}) — "
                f"{src.attribution_text}"
            )[:500],
            ingested_at=src.ingested_at,
            source_type=src.source_type, status="approved", tier=src.tier,
            upstream_source_name=src.upstream_source_name,
            upstream_source_url=src.upstream_source_url,
            board=src.board, year=src.year, session=src.session,
            tags=list(src.tags) if src.tags else None,
            derived_from_id=src.id,
        )
        # R-66: a copy that would land with mismatched marks becomes a draft, so the gate applies.
        if marks_guard.is_blocked(copy):
            copy.status = "draft"
        for opt in src.options:
            copy.options.append(
                QuestionOption(label=opt.label, text=opt.text,
                               is_correct=opt.is_correct, sort_order=opt.sort_order)
            )
        copy.slos = list(src.slos)
        db.add(copy)
        db.flush()
        return copy

    # ---------- Slice 4: flags ----------
    @classmethod
    def flag(
        cls, scope: TenantScope, db: Session, *,
        question_id: int, user_id: int, reason: str, comment: str | None
    ) -> QuestionFlag:
        q = cls.get_scoped(scope, db, question_id)     # 404 if not visible to this school
        existing = db.execute(
            select(QuestionFlag).where(
                QuestionFlag.question_id == q.id,
                QuestionFlag.school_id == scope.school_id,
                QuestionFlag.flagged_by_user_id == user_id,
                QuestionFlag.status == "open",
            )
        ).scalars().first()
        if existing:
            existing.reason, existing.comment = reason, comment
            db.flush()
            return existing
        flag = QuestionFlag(
            question_id=q.id, school_id=scope.school_id, flagged_by_user_id=user_id,
            reason=reason, comment=comment, status="open",
        )
        db.add(flag)
        db.flush()
        return flag

    @classmethod
    def open_flag_counts(cls, scope: TenantScope, db: Session) -> dict[int, int]:
        rows = db.execute(
            select(QuestionFlag.question_id, func.count(QuestionFlag.id))
            .where(QuestionFlag.school_id == scope.school_id, QuestionFlag.status == "open")
            .group_by(QuestionFlag.question_id)
        ).all()
        return {int(qid): int(n) for qid, n in rows}

    @classmethod
    def similar(
        cls, scope: TenantScope, db: Session, *, question: Question, limit: int = 5
    ) -> list[tuple[Question, float]]:
        """Near-duplicates of one question (Slice 4 / risk register D-02).

        Token-set similarity over the stem, restricted to the same class/subject/item type
        so the suggestions are comparable. The tokenizer is `stem_tokens`, shared with the
        duplicate review (`app.routers.analytics`).
        """
        tokens = stem_tokens
        mine = tokens(question.stem_ur or question.stem_en)
        if not mine:
            return []
        rows = db.execute(
            cls.visible_to(scope, include_archived=True).where(
                Question.id != question.id,
                Question.class_level == question.class_level,
                Question.subject == question.subject,
                Question.item_type == question.item_type,
            ).options(selectinload(Question.options))
        ).scalars().all()
        scored = []
        for other in rows:
            theirs = tokens(other.stem_ur or other.stem_en)
            if not theirs:
                continue
            jaccard = len(mine & theirs) / len(mine | theirs)
            if jaccard >= 0.55:
                scored.append((other, round(jaccard, 3)))
        return sorted(scored, key=lambda pair: -pair[1])[:limit]

    # ---------- Slice 4: Bloom meter + SLO coverage ----------
    @classmethod
    def bloom_distribution(
        cls, scope: TenantScope, db: Session, *, class_level: int, subject: str,
        item_type: str | None = None, chapter_no: int | None = None,
        ownership: str = "all", slo_code: str | None = None, bloom_level: int | None = None,
    ) -> dict[int, int]:
        """Bloom counts over the WHOLE filtered set, using the bank's own filter builder, so the
        meter always describes exactly the questions the pager is counting."""
        stmt = cls._filtered(
            scope, class_level=class_level, subject=subject, item_type=item_type,
            chapter_no=chapter_no, ownership=ownership, slo_code=slo_code,
            bloom_level=bloom_level,
        ).with_only_columns(Question.bloom_level, func.count(Question.id)).group_by(Question.bloom_level)
        return {int(b or 1): int(n) for b, n in db.execute(stmt).all()}

    @classmethod
    def slo_coverage(
        cls, scope: TenantScope, db: Session, *, class_level: int, subject: str,
        item_type: str | None = None, chapter_no: int | None = None,
        ownership: str = "all", slo_code: str | None = None, bloom_level: int | None = None,
    ) -> dict[int, dict]:
        """How many questions carry each SLO, over the filtered set."""
        q_ids = cls._filtered(
            scope, class_level=class_level, subject=subject, item_type=item_type,
            chapter_no=chapter_no, ownership=ownership, slo_code=slo_code,
            bloom_level=bloom_level,
        ).with_only_columns(Question.id).subquery()
        rows = db.execute(
            select(SLO.id, SLO.code, SLO.chapter_no, SLO.text_en, SLO.cognitive_level,
                   func.count(question_slos.c.question_id))
            .join(question_slos, question_slos.c.slo_id == SLO.id)
            .where(question_slos.c.question_id.in_(select(q_ids.c.id)))
            .where(SLO.class_level == class_level, SLO.subject == subject)
            .group_by(SLO.id)
        ).all()
        return {
            int(sid): {"code": code, "chapter_no": ch, "text_en": text,
                       "cognitive_level": level, "questions": int(n)}
            for sid, code, ch, text, level, n in rows
        }

def _paper_question_ids(paper: Paper) -> set[int]:
    return {item.question_id for sec in paper.sections for item in sec.items}


class PaperRepository:
    """Papers are NEVER global: every paper belongs to exactly one school."""

    @staticmethod
    def scoped(scope: TenantScope) -> Select:
        return select(Paper).where(
            scoped_clause(Paper.school_id, scope, include_global=False)
        )

    @classmethod
    def list_for_school(cls, scope: TenantScope, db: Session, limit: int = 100) -> list[Paper]:
        stmt = (
            cls.scoped(scope)
            .options(selectinload(Paper.sections))
            .order_by(Paper.created_at.desc())
            .limit(limit)
        )
        return list(db.execute(stmt).scalars().all())

    # ------------------------------------------------------------------
    # Slice 5 — variant families
    # ------------------------------------------------------------------
    @classmethod
    def family(cls, scope: TenantScope, db: Session, paper: Paper) -> list[Paper]:
        """Every member of this paper's family, the root first then A, B, C…

        A pre-Slice-5 paper is a family of one, so the caller never needs a special
        case: `family()[0]` is always the root.
        """
        root_id = paper.base_paper_id or paper.id
        members = list(db.execute(
            cls.scoped(scope)
            .where(or_(Paper.id == root_id, Paper.base_paper_id == root_id))
            .options(selectinload(Paper.sections).selectinload(PaperSection.items))
            .order_by(Paper.variant_code.is_(None), Paper.variant_code, Paper.id)
        ).scalars().all())
        # keep the root physically first even if it is letterless
        members.sort(key=lambda m: (m.id != root_id, m.variant_code or ""))
        return members

    @classmethod
    def family_overlap(cls, scope: TenantScope, db: Session,
                       papers: Sequence[Paper]) -> list[dict]:
        """How much the variants of a family actually differ.

        Disjointness is best-effort by design (`generator._split_unseen`): a school with
        30 short questions cannot produce 26 fully independent papers. Rather than let a
        teacher believe otherwise, every shared question is reported back with the
        letters it appears on.
        """
        ids_by_paper = {p.id: _paper_question_ids(p) for p in papers}
        holders: dict[int, set[int]] = defaultdict(set)
        for pid, qids in ids_by_paper.items():
            for qid in qids:
                holders[qid].add(pid)

        # fetch the codes of the shared questions only (usually a short list)
        shared_ids = {qid for qid, papers_with in holders.items() if len(papers_with) > 1}
        codes: dict[int, str] = {}
        if shared_ids:
            rows = db.execute(
                select(Question.id, Question.code).where(Question.id.in_(shared_ids))
            ).all()
            codes = {qid: code for qid, code in rows}

        letter_of = {p.id: (p.variant_code or "—") for p in papers}
        report = []
        for p in papers:
            shared = [
                {
                    "question_id": qid,
                    "code": codes.get(qid, f"#{qid}"),
                    "also_on": sorted(
                        letter_of[other] for other in holders[qid] if other != p.id
                    ),
                }
                for qid in sorted(ids_by_paper[p.id])
                if len(holders[qid]) > 1
            ]
            total = len(ids_by_paper[p.id])
            report.append({
                "paper_id": p.id,
                "code": p.code,
                "variant_code": p.variant_code,
                "question_count": total,
                "unique_count": total - len(shared),
                "shared": shared,
            })
        return report

    @classmethod
    def get_scoped(cls, scope: TenantScope, db: Session, paper_id: int) -> Paper:
        """404 — not 403 — when the paper belongs to another school, so the
        existence of another tenant's paper is not disclosed."""
        stmt = (
            cls.scoped(scope)
            .where(Paper.id == paper_id)
            .options(
                selectinload(Paper.pattern),
                selectinload(Paper.sections)
                .selectinload(PaperSection.items)
                .selectinload(PaperQuestion.question)
                .selectinload(Question.options),
            )
        )
        paper = db.execute(stmt).scalars().first()
        if paper is None:
            from fastapi import HTTPException, status as _s

            raise HTTPException(_s.HTTP_404_NOT_FOUND, "Paper not found")
        return paper


class PatternRepository:
    """Board patterns are shared templates unless a school has authored its own."""

    @staticmethod
    def visible_to(scope: TenantScope) -> Select:
        return select(BoardPattern).where(
            scoped_clause(BoardPattern.school_id, scope, include_global=True)
        )

    @classmethod
    def list_all(cls, scope: TenantScope, db: Session) -> list[BoardPattern]:
        stmt = cls.visible_to(scope).options(
            selectinload(BoardPattern.sections)
        )
        rows = list(db.execute(stmt).scalars().all())
        tier_rank = {
            "verified · official PDF": 0,
            "verified · 5 secondary sources": 1,
            "provisional": 2,
        }
        # default first, then the best-evidenced tier, then a stable alphabetical tail
        return sorted(rows, key=lambda p: (not p.is_default, tier_rank.get(p.status, 3), p.code))

    @classmethod
    def get_scoped(cls, scope: TenantScope, db: Session, code: str) -> BoardPattern:
        stmt = cls.visible_to(scope).where(BoardPattern.code == code).options(
            selectinload(BoardPattern.sections)
        )
        pattern = db.execute(stmt).scalars().first()
        if pattern is None:
            from fastapi import HTTPException, status as _s

            raise HTTPException(_s.HTTP_404_NOT_FOUND, f"Pattern {code} not found")
        return pattern


class SchoolRepository:
    """NOT tenant-scoped — this is the SuperAdmin's view of the platform.

    Deliberately lives apart from the scoped repositories so that "which queries may
    cross tenants" is answerable by reading one class.
    """

    @staticmethod
    def list_all(db: Session) -> list[School]:
        return list(db.execute(select(School).order_by(School.name)).scalars().all())

    @staticmethod
    def by_slug(db: Session, slug: str) -> Optional[School]:
        return db.execute(select(School).where(School.slug == slug)).scalars().first()

    @staticmethod
    def users_of(db: Session, school_id: int) -> list[User]:
        return list(
            db.execute(
                select(User).where(User.school_id == school_id).order_by(User.role, User.email)
            ).scalars().all()
        )


def mark_question_used(db: Session, question: Question) -> None:
    question.usage_count = (question.usage_count or 0) + 1
    question.last_used_at = datetime.now(timezone.utc)
