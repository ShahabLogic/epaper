"""ORM models for Slice 1.

Deliberately minimal but shaped like the final schema in
docs/03-architecture-and-plan.md §2, so later slices extend rather than rewrite.

Notable now:
  * `School` exists even though Slice 1 has a single hardcoded teacher, because the
    Tier A/B visibility gate (`QuestionRepository.visible_to`) is school-scoped.
  * `Question` carries all six mandatory provenance fields.
  * `enable_tier_b_pool` exists and defaults OFF. Tier B is out of Slice 1 scope,
    but the gate reads this column so the control exists before the data does.
"""
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, String, Table, Text,
    UniqueConstraint, Index,
)
from sqlalchemy.orm import relationship

from app.database import Base


def _now():
    return datetime.now(timezone.utc)


# ---- roles (Slice 2) --------------------------------------------------------
ROLE_SUPER_ADMIN = "super_admin"     # us. Creates schools, invites SchoolAdmins.
ROLE_SCHOOL_ADMIN = "school_admin"   # runs one school, invites its teachers.
ROLE_TEACHER = "teacher"             # generates papers within own school.
ROLE_STUDENT = "student"             # read-only stub.

ROLES = (ROLE_SUPER_ADMIN, ROLE_SCHOOL_ADMIN, ROLE_TEACHER, ROLE_STUDENT)
# Roles that belong to a school. SuperAdmin deliberately is NOT one.
SCHOOL_ROLES = (ROLE_SCHOOL_ADMIN, ROLE_TEACHER, ROLE_STUDENT)


class School(Base):
    """A tenant. Every content row belongs to exactly one school, or to none.

    `school_id IS NULL` on a content row means GLOBAL (the shared board bank);
    a non-null value means the row is private to that school.
    """
    __tablename__ = "schools"
    id = Column(Integer, primary_key=True)
    name = Column(String(200), nullable=False, default="Demo School")
    slug = Column(String(80), nullable=False, unique=True, index=True)
    is_active = Column(Boolean, nullable=False, default=True)
    # Tier B gate. Default OFF — see docs/03-seed-content-strategy-FINAL.md §4.3
    enable_tier_b_pool = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=_now)
    # --- Tier B consent state (spec: enabling requires accepting a versioned
    # --- liability disclaimer; bumping the version forces re-acceptance) --------
    tier_b_disclaimer_version = Column(String(20), nullable=True)
    tier_b_accepted_at = Column(DateTime(timezone=True), nullable=True)
    users = relationship("User", back_populates="school")
    tier_b_consents = relationship("TierBConsent", back_populates="school")

    @property
    def tier_b_active(self) -> bool:
        """True only when the toggle is ON **and** the current disclaimer version has
        been accepted. A new disclaimer version therefore switches Tier B off until the
        SchoolAdmin accepts it again — failing closed, never open."""
        from app.config import TIER_B_DISCLAIMER_VERSION

        return bool(self.enable_tier_b_pool) and (
            self.tier_b_disclaimer_version == TIER_B_DISCLAIMER_VERSION
        )


class User(Base):
    """Every human who logs in.

    `school_id` is NULL only for SuperAdmin — the platform operator, who manages
    schools and user accounts but is deliberately NOT a member of any school, so
    cannot read school content at all (see TenantScope in app/tenancy.py).
    """
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=True, index=True)
    email = Column(String(200), nullable=False, unique=True, index=True)
    full_name = Column(String(200), nullable=False)
    hashed_password = Column(String(300), nullable=False)
    role = Column(String(20), nullable=False, default=ROLE_TEACHER, index=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=_now)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    school = relationship("School", back_populates="users")

    __table_args__ = (
        Index("ix_user_school_role", "school_id", "role"),
    )


class Invitation(Base):
    """Invite-by-link. No SMTP in the sandbox, so the plaintext token is shown
    ONCE at creation and only its SHA-256 hash is stored.

    Lifecycle: created -> (redeemed | revoked | expired). Regenerating issues a
    brand-new token and revokes the old row, so a leaked link dies immediately.
    """
    __tablename__ = "invitations"
    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    email = Column(String(200), nullable=False, index=True)
    role = Column(String(20), nullable=False)                    # school_admin | teacher
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    invited_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    accepted_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    school = relationship("School")

    @property
    def status(self) -> str:
        """Derived, never stored — one source of truth for the four states."""
        if self.revoked_at is not None:
            return "revoked"
        if self.used_at is not None:
            return "redeemed"
        exp = self.expires_at
        if exp is not None:
            # SQLite returns naive datetimes; compare in UTC regardless.
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if _now() >= exp:
                return "expired"
        return "pending"


class AuditLog(Base):
    """Append-only record of privileged actions. Slice 2 writes: school.created,
    invitation.created/regenerated/revoked/redeemed, user.login, paper.generated."""
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=True, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    actor_email = Column(String(200), nullable=True)
    action = Column(String(60), nullable=False, index=True)
    entity = Column(String(60), nullable=True)
    entity_id = Column(String(60), nullable=True)
    detail = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now, nullable=False, index=True)


#: Tables that record what happened and must never be rewritten. `migrations/
#: versions/0008_takedown.py` installs a DATABASE TRIGGER on each of them that
#: aborts UPDATE and DELETE, so the append-only rule holds for a `psql` session or a
#: mis-written script — not only for code that happened to go through the ORM.
#: See risk register R-48.
APPEND_ONLY_TABLES = ("audit_log", "source_purges")


class SourcePurge(Base):
    """One row per takedown action — dry run, purge, or reinstate.

    This is the audit record behind `docs/TAKEDOWN.md`. It exists because a takedown
    is the one operation where being unable to prove what you did is as bad as doing
    it wrong: a rights-holder who asks "what did you remove, when, and at whose
    request" gets this table, not a recollection.

    It is append-only by construction (no route updates or deletes a row) AND by
    database trigger (see `APPEND_ONLY_TABLES`), because an audit table that a future
    convenience feature can edit is not an audit table.

    Columns beyond the original specification, and why:
      * `actor_email`   — a user row can be deleted; the email cannot. `audit_log`
                          denormalises it for the same reason.
      * `resolved_source_name` — the `source_id` in the URL is what the operator
                          typed; this is what it resolved to. Stored so a dispute
                          about scope can be settled from the row alone.
      * `detail`        — the by-status breakdown and paper counts at the moment of
                          the action, so the numbers quoted to the requester are
                          recoverable even after the data moves on.
    """

    __tablename__ = "source_purges"
    id = Column(Integer, primary_key=True)
    #: as supplied in the URL path: a registry key ("ustad360") or any source name
    #: we hold rows for, registry or not.
    source_id = Column(String(120), nullable=False, index=True)
    resolved_source_name = Column(String(200), nullable=True)
    #: dry_run | purge | reinstate
    action = Column(String(20), nullable=False, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    actor_email = Column(String(200), nullable=True)
    reason = Column(Text, nullable=False)
    requester = Column(String(200), nullable=True)
    affected_count = Column(Integer, nullable=False, default=0)
    #: SHA-256 over the canonical manifest (question ids + paper ids). A dry run and
    #: the purge that confirms it produce the SAME hash, which is what lets an
    #: operator prove the purge they ran is the one they previewed.
    manifest_hash = Column(String(64), nullable=False, index=True)
    detail = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now, nullable=False, index=True)


class TierBConsent(Base):
    """One row per acceptance of the Tier B liability disclaimer.

    The school row keeps the *current* state (`tier_b_disclaimer_version`); this table
    is the evidence: who accepted, when, from where, and to which wording.
    """
    __tablename__ = "tier_b_consents"
    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    disclaimer_version = Column(String(20), nullable=False)
    accepted_at = Column(DateTime(timezone=True), default=_now, nullable=False)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(300), nullable=True)
    school = relationship("School", back_populates="tier_b_consents")


class TierBUsage(Base):
    """Every use of a Tier B question on a generated paper (spec: internal marker).

    Written at generation time so the question "which papers used quarantined
    third-party content, and who made them" is answerable without re-deriving it.
    """
    __tablename__ = "tier_b_usage"
    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    question_id = Column(Integer, ForeignKey("questions.id"), nullable=False, index=True)
    paper_id = Column(Integer, ForeignKey("papers.id"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=_now, nullable=False)


# ---- SLOs (Slice 4): the learning outcomes a question can be tagged against ------
question_slos = Table(
    "question_slos",
    Base.metadata,
    Column("question_id", Integer, ForeignKey("questions.id"), primary_key=True),
    Column("slo_id", Integer, ForeignKey("slos.id"), primary_key=True),
    # Tag provenance (Package B, owner decision): where the TAG came from, separate from
    # where the QUESTION came from. board = a board document maps it (none today);
    # authored = we tagged our own question; inferred = our classifier tagged someone
    # else's question, not board-certified.
    Column("slo_source", String(20), nullable=False, default="authored",
           server_default="authored"),
)


class SLO(Base):
    """A Student Learning Outcome — the unit a board's SLO-based papers are built from.

    The BISE Attock Table of Specifications we hold states the paper covers 120 SLOs
    but does not list them, so this set is authored (clearly marked as such, with the
    same six provenance fields every other content row carries) and can be replaced by
    a board list the moment one is available: the shape is what matters.
    """
    __tablename__ = "slos"
    id = Column(Integer, primary_key=True)
    code = Column(String(40), nullable=False, unique=True, index=True)   # PHY9-3.2
    class_level = Column(Integer, nullable=False, index=True)
    subject = Column(String(60), nullable=False, index=True)
    chapter_no = Column(Integer, nullable=False, index=True)
    text_en = Column(Text, nullable=False)
    text_ur = Column(Text, nullable=True)
    # knowledge | understanding | application — the three levels the board's own ToS
    # groups items by ("Table 2: Cognitive level of items")
    cognitive_level = Column(String(20), nullable=False, default="understanding")
    # six mandatory provenance fields, exactly as Question carries them
    source_dataset = Column(String(120), nullable=False)
    source_url = Column(String(500), nullable=True)
    license = Column(String(60), nullable=False)
    license_url = Column(String(500), nullable=True)
    attribution_text = Column(String(500), nullable=False)
    ingested_at = Column(String(40), nullable=False)
    source_type = Column(String(30), nullable=False, default="authored")
    status = Column(String(20), nullable=False, default="approved", index=True)
    questions = relationship("Question", secondary=question_slos, back_populates="slos")


class QuestionFlag(Base):
    """A teacher saying "this question is wrong" — and the trail of what happened next.

    Created by any teacher in the school; resolved by a SchoolAdmin. An OPEN flag also
    removes the question from the generator pool (see `QuestionRepository.candidates`),
    so a suspected-wrong item cannot keep being printed while it waits for review.
    """
    __tablename__ = "question_flags"
    id = Column(Integer, primary_key=True)
    question_id = Column(Integer, ForeignKey("questions.id"), nullable=False, index=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    flagged_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    reason = Column(String(40), nullable=False)       # wrong_answer | typo | ...
    comment = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="open", index=True)  # open|resolved|dismissed
    resolution = Column(String(30), nullable=True)     # fixed | kept | archived
    resolution_note = Column(Text, nullable=True)
    resolved_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now, nullable=False)

    question = relationship("Question", back_populates="flags")
    reporter = relationship("User", foreign_keys=[flagged_by_user_id])
    resolver = relationship("User", foreign_keys=[resolved_by_user_id])


class Question(Base):
    __tablename__ = "questions"

    id = Column(Integer, primary_key=True)
    code = Column(String(40), nullable=False, unique=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=True)  # NULL = global bank
    class_level = Column(Integer, nullable=False, index=True)
    subject = Column(String(60), nullable=False, index=True)
    chapter_no = Column(Integer, nullable=False, index=True)
    item_type = Column(String(20), nullable=False, index=True)   # mcq | short | long
    language = Column(String(8), nullable=False, default="en")   # en | ur
    difficulty = Column(String(10), nullable=False, default="medium")
    bloom_level = Column(Integer, nullable=False, default=1)
    marks = Column(Integer, nullable=False, default=1)
    topic = Column(String(120), nullable=True, index=True)  # Phase D: free-text topic within a chapter
    # R-66: marks are checked against the governing pattern. mismatch blocks approval until overridden.
    marks_check = Column(String(20), nullable=True)   # mismatch | overridden | no_pattern | NULL
    marks_override_reason = Column(Text, nullable=True)
    marks_original = Column(Integer, nullable=True)   # marks before the 0018 alignment (for downgrade)

    stem_en = Column(Text, nullable=True)
    stem_ur = Column(Text, nullable=True)
    answer_en = Column(Text, nullable=True)
    answer_ur = Column(Text, nullable=True)

    # ---- six mandatory provenance fields (enforced NOT NULL) ----
    source_dataset = Column(String(120), nullable=False)
    source_url = Column(String(500), nullable=True)
    license = Column(String(60), nullable=False)
    license_url = Column(String(500), nullable=True)
    attribution_text = Column(String(500), nullable=False)
    ingested_at = Column(String(40), nullable=False)

    # ---- lineage ----
    source_type = Column(String(30), nullable=False, index=True)  # authored|past_paper|model_paper|dataset|textbook_extract|ai_generated|imported
    # approved | draft | quarantined | archived
    # `draft` is Slice 6: an AI-generated item awaiting a human. It is excluded from the
    # bank and from every generator draw by QuestionRepository.visible_to.
    status = Column(String(20), nullable=False, default="approved", index=True)
    tier = Column(String(2), nullable=False, default="C")         # A | B | C
    upstream_source_name = Column(String(200), nullable=True)
    upstream_source_url = Column(String(500), nullable=True)
    # MEGA-TURN #5 (R-59, R-53): a provenance or review note, e.g. the excluded-upstream
    # notice or "Class level unknown". Written by the import and review code, never by users.
    source_note = Column(String(300), nullable=True)
    board = Column(String(60), nullable=True)
    year = Column(Integer, nullable=True)
    session = Column(String(30), nullable=True)   # "Annual-I 2026", "1st Term", ...
    tags = Column(JSON, nullable=True)            # free-form teacher tags

    usage_count = Column(Integer, nullable=False, default=0)
    last_used_at = Column(DateTime(timezone=True), nullable=True)

    # ---- Slice 4: authorship, editability and the review trail ----
    # Who put this row here. `school_id` decides who may edit it; this records who did.
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime(timezone=True), onupdate=_now, nullable=True)
    # soft delete: a question on an already-generated paper is never destroyed
    archived_at = Column(DateTime(timezone=True), nullable=True)
    # a copy made from the shared bank keeps a pointer to what it came from
    derived_from_id = Column(Integer, ForeignKey("questions.id"), nullable=True)

    # ---- Slice 2.5: takedown (soft delete, never a hard delete) --------------
    # A rights-holder asks for their content to be withdrawn. We stop showing it,
    # but we do not destroy the row: a paper already printed still references it, the
    # audit trail still needs it, and a withdrawn claim has to be reversible.
    # `purged_at` is therefore a *visibility* marker, not a tombstone — setting all
    # four columns back to NULL reinstates the question exactly as it was, status and
    # tier included, because neither was overwritten on the way out.
    purged_at = Column(DateTime(timezone=True), nullable=True, index=True)
    purged_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    purge_reason = Column(Text, nullable=True)
    purge_requester = Column(String(200), nullable=True)

    # ---- Slice 6: AI generation lineage ----
    # A generated item is born `status='draft'`, which takes it out of the bank AND out
    # of every generator draw until a human approves it (see repository.visible_to).
    # These five columns are the evidence the reviewer needs in order to decide: which
    # run produced it, what the judge said, the passage it was grounded in, and how
    # closely it resembles something already in the bank.
    ai_generation_id = Column(Integer, ForeignKey("ai_generations.id"), nullable=True, index=True)
    ai_verdict = Column(String(16), nullable=True)        # pass | weak | fail
    ai_verdict_notes = Column(Text, nullable=True)
    ai_grounding = Column(Text, nullable=True)
    ai_similarity = Column(Float, nullable=True)

    slos = relationship("SLO", secondary=question_slos, back_populates="questions")
    flags = relationship(
        "QuestionFlag", back_populates="question", cascade="all, delete-orphan",
        order_by="QuestionFlag.created_at.desc()",
    )

    options = relationship(
        "QuestionOption", back_populates="question",
        cascade="all, delete-orphan", order_by="QuestionOption.sort_order",
    )

    __table_args__ = (
        Index("ix_q_lookup", "class_level", "subject", "item_type", "status"),
        Index("ix_q_chapter", "class_level", "subject", "chapter_no"),
    )


class QuestionOption(Base):
    __tablename__ = "question_options"
    id = Column(Integer, primary_key=True)
    question_id = Column(Integer, ForeignKey("questions.id"), nullable=False, index=True)
    label = Column(String(2), nullable=False)
    text = Column(Text, nullable=False)
    is_correct = Column(Boolean, nullable=False, default=False)
    sort_order = Column(Integer, nullable=False, default=0)
    question = relationship("Question", back_populates="options")


class BoardPattern(Base):
    __tablename__ = "board_patterns"
    id = Column(Integer, primary_key=True)
    code = Column(String(60), nullable=False, unique=True, index=True)
    board = Column(String(60), nullable=False)
    class_level = Column(Integer, nullable=False)
    subject = Column(String(60), nullable=False)
    name = Column(String(200), nullable=False)
    total_marks = Column(Integer, nullable=False)
    duration_minutes = Column(Integer, nullable=False, default=150)
    practical_marks = Column(Integer, nullable=False, default=0)
    version = Column(Integer, nullable=False, default=1)
    # Status tiers (see seed_data/patterns.json _meta.STATUS_TIERS):
    #   "verified · official PDF"        primary board document held in data/raw/
    #   "verified · 5 secondary sources" 5+ independent publishers agree, no primary doc
    #   "custom"                         teacher-authored variant, never authoritative
    #   "provisional"                    placeholder, must not be used for assessment
    status = Column(String(40), nullable=False, default="provisional")
    source_url = Column(String(500), nullable=True)
    # plain-language explanation of HOW FAR the claim has been checked, shown to the teacher
    verification_note = Column(Text, nullable=True)
    extra_source_urls = Column(JSON, nullable=True)
    chapter_weightage_pct = Column(JSON, nullable=True)   # official TOS weightage, when published
    # the pattern the dashboard pre-selects; data, so a school can change it without a deploy
    is_default = Column(Boolean, nullable=False, default=False)
    # NULL = a global board template every school sees; set = a school's own pattern.
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=True, index=True)

    # ---- currency axis: does this document still govern the upcoming exam? ----
    # (orthogonal to `status`, which is how well the transcription was verified)
    document_name = Column(String(300), nullable=True)
    document_year = Column(String(120), nullable=True)
    document_url = Column(String(500), nullable=True)
    scheme_status = Column(String(20), nullable=False, default="provisional")  # current|superseded|house|provisional
    practical_note = Column(Text, nullable=True)

    # Section A distribution, e.g. {"1":1,"2":1,"3":2,...} — straight from the pairing scheme
    mcq_chapter_quotas = Column(JSON, nullable=True)
    # Cognitive (K/U/A) split per section, TOS-derived, e.g.
    # {"source": "...", "sections": {"A": {"K":3,"U":7,"A":2}, ...}}. NULL means the
    # pattern has no published cognitive spec and the SLO toggle stays disabled.
    cognitive_spec = Column(JSON, nullable=True)
    sections = relationship(
        "PatternSection", back_populates="pattern",
        cascade="all, delete-orphan", order_by="PatternSection.sort_order",
    )


class PatternSection(Base):
    __tablename__ = "pattern_sections"
    id = Column(Integer, primary_key=True)
    pattern_id = Column(Integer, ForeignKey("board_patterns.id"), nullable=False, index=True)
    code = Column(String(4), nullable=False)
    title_en = Column(String(200), nullable=False)
    item_type = Column(String(20), nullable=False)
    section_marks = Column(Integer, nullable=False)
    items_to_set = Column(Integer, nullable=False)
    items_to_attempt = Column(Integer, nullable=False)
    marks_per_item = Column(Integer, nullable=False, default=1)
    instruction_en = Column(Text, nullable=True)
    sort_order = Column(Integer, nullable=False, default=0)
    pattern = relationship("BoardPattern", back_populates="sections")
    baskets = relationship(
        "PatternBasket", back_populates="section",
        cascade="all, delete-orphan", order_by="PatternBasket.sort_order",
    )


class PatternBasket(Base):
    """A sub-question of a real board paper, e.g. Section B's Q.2.

    Real BISE papers do not ask "answer 15 of 24 short questions" — they ask
    "answer any FIVE of the eight parts of Q.2", and Q.2 draws from a fixed set of
    chapters. This table models that: each basket is one printed sub-question with
    its own chapter scope and its own attempt rule.

    Two ways to express the draw:
      * `chapter_quotas` — {"1": 3, "2": 2, "3": 3}: exact count per chapter
        (this is how the published pairing scheme specifies it)
      * `chapters` + `items_to_set` — draw N items from the given chapters
    """
    __tablename__ = "pattern_baskets"
    id = Column(Integer, primary_key=True)
    pattern_section_id = Column(Integer, ForeignKey("pattern_sections.id"), nullable=False, index=True)
    label = Column(String(20), nullable=False)                 # "Q.2"
    chapter_ids = Column(JSON, nullable=True)                  # [1, 2, 3]
    chapter_quotas = Column(JSON, nullable=True)               # {"1": 3, "2": 2, "3": 3}
    items_to_set = Column(Integer, nullable=False, default=0)
    items_to_attempt = Column(Integer, nullable=False, default=0)
    sort_order = Column(Integer, nullable=False, default=0)
    section = relationship("PatternSection", back_populates="baskets")


class Paper(Base):
    __tablename__ = "papers"
    id = Column(Integer, primary_key=True)
    code = Column(String(30), nullable=False, unique=True, index=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    pattern_id = Column(Integer, ForeignKey("board_patterns.id"), nullable=False)
    title_en = Column(String(250), nullable=False)
    title_ur = Column(String(250), nullable=True)
    class_level = Column(Integer, nullable=False)
    subject = Column(String(60), nullable=False)
    session_label = Column(String(80), nullable=True)
    duration_minutes = Column(Integer, nullable=False)
    total_marks = Column(Integer, nullable=False)
    school_name = Column(String(200), nullable=False)
    watermark_text = Column(String(120), nullable=True)
    show_answer_key = Column(Boolean, nullable=False, default=True)
    shuffle_seed = Column(Integer, nullable=False)
    # --- Slice 5: A–Z anti-cheating variants ---------------------------------
    # A paper with `base_paper_id` set is a sibling of that base paper: same pattern,
    # same blueprint, different questions (as disjoint as the visible bank allows).
    # The base itself keeps `base_paper_id = NULL` and carries code "A".
    variant_code = Column(String(2), nullable=True)          # "A" … "Z"
    base_paper_id = Column(Integer, ForeignKey("papers.id"), nullable=True, index=True)
    # Optional chapter restriction the teacher asked for ("1,3,5"). Persisted so a
    # variant of this paper draws from exactly the same pool its base did.
    chapter_filter = Column(String(80), nullable=True)
    # snapshot of the school's Tier B state when this paper was generated, so the
    # printed disclosure is historically true even after the toggle changes
    tier_b_enabled = Column(Boolean, nullable=False, default=False)
    contains_tier_b = Column(Boolean, nullable=False, default=False)
    # --- Slice 2.5: takedown. Not a download counter — a marker that a copy of this
    # --- paper left the building at least once. A rights-holder is entitled to know
    # --- whether material they own was already handed out, and a dry run has to be
    # --- able to say so. Deliberately a timestamp, not a count: it answers "was this
    # --- exported", which is the question that matters, and it cannot drift.
    last_exported_at = Column(DateTime(timezone=True), nullable=True)
    # Package B: what the cognitive matching did when this paper was drawn — requested
    # vs delivered per section, fallbacks, and tag sources. NULL = matching was off.
    cognitive_report = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now)
    pattern = relationship("BoardPattern")
    sections = relationship(
        "PaperSection", back_populates="paper",
        cascade="all, delete-orphan", order_by="PaperSection.sort_order",
    )


VARIANT_LETTERS = [chr(c) for c in range(ord("A"), ord("Z") + 1)]     # A … Z


def variant_label(code: str | None) -> str:
    """Human label for a variant code. `None` means a pre-Slice-5 paper."""
    return f"Variant {code}" if code else ""


class PaperSection(Base):
    __tablename__ = "paper_sections"
    id = Column(Integer, primary_key=True)
    paper_id = Column(Integer, ForeignKey("papers.id"), nullable=False, index=True)
    code = Column(String(4), nullable=False)
    title_en = Column(String(200), nullable=False)
    instruction_en = Column(Text, nullable=True)
    items_to_attempt = Column(Integer, nullable=False)
    marks_per_item = Column(Integer, nullable=False)
    section_marks = Column(Integer, nullable=False)
    sort_order = Column(Integer, nullable=False, default=0)
    paper = relationship("Paper", back_populates="sections")
    items = relationship(
        "PaperQuestion", back_populates="section",
        cascade="all, delete-orphan", order_by="PaperQuestion.sort_order",
    )


class PaperQuestion(Base):
    __tablename__ = "paper_questions"
    id = Column(Integer, primary_key=True)
    paper_section_id = Column(Integer, ForeignKey("paper_sections.id"), nullable=False, index=True)
    question_id = Column(Integer, ForeignKey("questions.id"), nullable=False, index=True)
    sort_order = Column(Integer, nullable=False, default=0)
    marks = Column(Integer, nullable=False, default=1)
    # which printed sub-question this item belongs to ("Q.2"), so the PDF can
    # regroup items into their baskets after a round-trip through the DB
    block_label = Column(String(20), nullable=True)
    block_sort = Column(Integer, nullable=False, default=0)
    block_attempt = Column(Integer, nullable=True)   # "attempt any N of M" within this printed block
    # ---- Slice 2.5: takedown -------------------------------------------------
    # Set when the question this slot points at is purged. The SLOT survives — a
    # teacher's paper is not deleted out from under them — but the next export prints
    # a "content removed" notice here instead of the question, in every format.
    # `purge_id` says which purge removed it, so reinstating that purge knows exactly
    # which slots to restore and leaves slots removed by a *different* purge alone.
    source_removed_at = Column(DateTime(timezone=True), nullable=True, index=True)
    purge_id = Column(Integer, ForeignKey("source_purges.id"), nullable=True, index=True)
    section = relationship("PaperSection", back_populates="items")
    question = relationship("Question")

    @property
    def is_source_removed(self) -> bool:
        return self.source_removed_at is not None

    __table_args__ = (
        UniqueConstraint("paper_section_id", "question_id", name="uq_paper_section_question"),
    )


class AIGeneration(Base):
    """One run of the AI generator — and the audit record it leaves behind.

    The point of this table is the last three counters. "I asked for ten questions and
    got six" is a reasonable thing for a teacher to want explained, so the run stores
    not only how many it kept but how many it rejected and the reason for each. A
    generation that produced nothing is just as much a result as one that produced ten,
    and it is recorded either way.
    """

    __tablename__ = "ai_generations"

    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)

    # who answered — never a credential, which is why no key column exists here
    provider = Column(String(40), nullable=False)
    model = Column(String(80), nullable=False)
    judge_model = Column(String(80), nullable=True)
    #: False for the deterministic offline provider. The UI says so plainly, because a
    #: teacher should never have to guess whether a model wrote what they are reading.
    is_real_model = Column(Boolean, nullable=False, default=False)

    # what it was asked to work from
    source_kind = Column(String(20), nullable=False)      # text | pdf | topic
    source_name = Column(String(200), nullable=True)
    source_chars = Column(Integer, nullable=False, default=0)
    topic = Column(String(200), nullable=True)
    passage_preview = Column(Text, nullable=True)

    class_level = Column(Integer, nullable=False)
    subject = Column(String(60), nullable=False)
    chapter_no = Column(Integer, nullable=False)
    item_type = Column(String(20), nullable=False)
    requested_count = Column(Integer, nullable=False)

    produced_count = Column(Integer, nullable=False, default=0)
    kept_count = Column(Integer, nullable=False, default=0)
    rejected_count = Column(Integer, nullable=False, default=0)
    #: list of {stem, reasons[]} — the rejects, kept so the shortfall is explainable
    rejected = Column(JSON, nullable=True)
    status = Column(String(20), nullable=False, default="complete")   # complete | failed
    error = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), default=_now, nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)

    requester = relationship("User", foreign_keys=[user_id])


class SloTagProposal(Base):
    """A proposed cognitive tag awaiting human review (Package B, step e).

    Proposals never touch `question_slos`. They sit here until a reviewer confirms,
    overrides or skips them on /admin/review; only then does a commit write the
    decided tags into the bank, carrying `slo_source` (inferred for Tier A, authored
    for our own questions). `state = ambiguous` rows are the untagged list: the
    classifier declined to choose, and untagged is not the same as wrongly tagged.
    """
    __tablename__ = "slo_tag_proposals"
    id = Column(Integer, primary_key=True)
    question_id = Column(Integer, ForeignKey("questions.id"), nullable=False, unique=True, index=True)
    pool = Column(String(12), nullable=False, index=True)            # tier_a | authored
    slo_source = Column(String(20), nullable=False)                  # inferred | authored
    proposed_level = Column(String(1), nullable=True)                # K | U | A (NULL = ambiguous)
    proposed_slo_id = Column(Integer, ForeignKey("slos.id"), nullable=True)
    confidence = Column(Float, nullable=True)                        # 0..1 hint, not a probability
    basis = Column(Text, nullable=False, default="")                 # why — shown to the reviewer
    state = Column(String(12), nullable=False, default="pending", index=True)
    # pending | confirmed | overridden | skipped | ambiguous
    final_level = Column(String(1), nullable=True)
    final_slo_id = Column(Integer, ForeignKey("slos.id"), nullable=True)
    decided_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    committed_at = Column(DateTime(timezone=True), nullable=True)


# ---------------------------------------------------------------------------
# Slice 7 — version history and near-duplicate decisions. Both are append-only
# (R-48): the guard lives in app/append_only.py and migration 0010 installs it.
# ---------------------------------------------------------------------------
class PaperRevision(Base):
    """One snapshot of a paper's state, taken at a moment that matters.

    `action` says why it was taken: `baseline` (first sight of a paper that predates
    history), `create` (generated), `export` (a copy left the building — the snapshot is
    what was printed), `edit` (metadata changed) or `restore` (an older snapshot was
    re-applied). Restoring never rewrites history; it appends a new revision.
    """
    __tablename__ = "paper_revisions"
    id = Column(Integer, primary_key=True)
    paper_id = Column(Integer, ForeignKey("papers.id"), nullable=False, index=True)
    revision_no = Column(Integer, nullable=False)
    action = Column(String(12), nullable=False)
    note = Column(String(300), nullable=True)
    content_hash = Column(String(64), nullable=False, index=True)
    snapshot = Column(JSON, nullable=False)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    actor_email = Column(String(200), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now, nullable=False)
    __table_args__ = (UniqueConstraint("paper_id", "revision_no", name="uq_paper_revision_no"),)


class DuplicateDecision(Base):
    """A reviewer's ruling on one near-duplicate pair (D-02). Append-only.

    The pair is stored with `question_low_id < question_high_id`, so a pair has one key
    however it was found. The latest row for a pair is its current decision.
    """
    __tablename__ = "duplicate_decisions"
    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    question_low_id = Column(Integer, ForeignKey("questions.id"), nullable=False, index=True)
    question_high_id = Column(Integer, ForeignKey("questions.id"), nullable=False, index=True)
    decision = Column(String(20), nullable=False)   # keep_both | archive_low | archive_high
    similarity = Column(Float, nullable=True)
    note = Column(Text, nullable=True)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    actor_email = Column(String(200), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now, nullable=False)


class SLOCertification(Base):
    """A SchoolAdmin certifies one INFERRED tag as authoritative for THEIR school (Slice 8).

    Why a separate table and not columns on `question_slos`: `question_slos` is keyed by
    question, and a shared board question is one row for every school. A certification written
    there would show up for a school that never made it. One row per (school, question, SLO)
    keeps the decision where it belongs.

    The base tag in `question_slos` is never changed. Revoking the certification sets
    `revoked_at`, and the school's view falls back to the base `slo_source` (inferred).
    Re-certifying clears `revoked_at`. Every change is also written to `audit_log`.
    """
    __tablename__ = "slo_certifications"
    __table_args__ = (
        UniqueConstraint("school_id", "question_id", "slo_id", name="uq_slo_cert_school_q_slo"),
    )
    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    question_id = Column(Integer, ForeignKey("questions.id"), nullable=False, index=True)
    slo_id = Column(Integer, ForeignKey("slos.id"), nullable=False, index=True)
    certified_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    certified_at = Column(DateTime(timezone=True), default=_now, nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    revoked_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)


class PdfFile(Base):
    """A document in the PDF library (Phase C). Global: every school sees the same library.

    `local_path` is relative to PDF_LIBRARY_ROOT. The original PDF is always what a reader
    opens; the OCR text in `pdf_pages` is only for search snippets.
    """
    __tablename__ = "pdf_files"
    id = Column(Integer, primary_key=True)
    sha256 = Column(String(64), nullable=False, unique=True, index=True)
    source_url = Column(Text, nullable=True)
    local_path = Column(Text, nullable=False)
    board = Column(String(60), nullable=False, index=True)
    class_level = Column(Integer, nullable=True, index=True)
    subject = Column(String(80), nullable=True, index=True)
    year = Column(Integer, nullable=True, index=True)
    session = Column(String(20), nullable=True)
    doc_type = Column(String(30), nullable=False, index=True)   # past_paper | model_paper
    page_count = Column(Integer, nullable=False, default=0)
    pages_unavailable = Column(Integer, nullable=False, default=0)
    excluded_reason = Column(String(200), nullable=True)        # set for legal text etc.: not searched
    indexed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now, nullable=False)


class PdfPage(Base):
    """One page of one library PDF. text is NULL when the page is 'text_unavailable'."""
    __tablename__ = "pdf_pages"
    __table_args__ = (UniqueConstraint("pdf_file_id", "page_no", name="uq_pdf_page"),)
    id = Column(Integer, primary_key=True)
    pdf_file_id = Column(Integer, ForeignKey("pdf_files.id"), nullable=False, index=True)
    page_no = Column(Integer, nullable=False)
    status = Column(String(20), nullable=False, index=True)     # ok | text_unavailable
    text = Column(Text, nullable=True)
    conf = Column(Float, nullable=True)                         # mean OCR word confidence, 0-100
    text_source = Column(String(20), nullable=False)            # text_layer | ocr


class SavedSearch(Base):
    """A named bank search (Phase D). scope='personal' is visible to its owner only;
    scope='school' is visible to every member of the school. Archived, never deleted."""
    __tablename__ = "saved_searches"
    id = Column(Integer, primary_key=True)
    school_id = Column(Integer, ForeignKey("schools.id"), nullable=False, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    scope = Column(String(10), nullable=False)                  # personal | school
    filters = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now, nullable=False)
    archived_at = Column(DateTime(timezone=True), nullable=True)
