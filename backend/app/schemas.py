"""Pydantic v2 schemas (request/response contracts)."""
from datetime import datetime
from typing import Literal, Optional

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# ---------- auth ----------
class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    teacher: "UserOut"          # kept as the field name for Slice-1 client compatibility
    landing: str = "/"          # where this role should land after sign-in


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    full_name: str
    role: str
    school_name: str
    school_id: int | None = None


# ---------- questions ----------
class OptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    label: str
    text: str
    is_correct: bool


class SLOTagOut(BaseModel):
    """One SLO tag as the requesting school sees it (Slice 8)."""
    slo_id: int
    code: str
    source: str        # board | authored | school_certified | inferred  (this school's view)
    base_source: str   # the stored tag's provenance, before any school's certification


class QuestionOut(BaseModel):
    id: int
    code: str
    class_level: int
    subject: str
    chapter_no: int
    chapter_title: Optional[str] = None
    item_type: str
    language: str
    difficulty: str
    bloom_level: int
    marks: int
    stem_en: Optional[str] = None
    stem_ur: Optional[str] = None
    answer_en: Optional[str] = None
    options: list[OptionOut] = Field(default_factory=list)
    # provenance
    source_dataset: str
    source_url: Optional[str] = None
    license: str
    license_url: Optional[str] = None
    attribution_text: str
    ingested_at: str
    source_type: str
    tier: str
    status: str
    upstream_source_name: Optional[str] = None
    board: Optional[str] = None
    year: Optional[int] = None
    session: Optional[str] = None
    tags: Optional[list[str]] = None
    # the normalised provenance badge (label + tooltip + source link)
    badge: dict
    # ---- Slice 4 ----
    school_id: Optional[int] = None       # None = shared bank
    editable: bool = False                # may this school change it?
    archived: bool = False
    open_flags: int = 0
    slo_ids: list[int] = Field(default_factory=list)
    slo_codes: list[str] = Field(default_factory=list)
    # Package B: provenance of each committed tag on this question (tag layer only)
    slo_sources: list[str] = Field(default_factory=list)
    slo_tags: list[SLOTagOut] = Field(default_factory=list)
    # Package B: provenance of each committed tag on this question (tag layer only)
    slo_sources: list[str] = Field(default_factory=list)
    slo_tags: list[SLOTagOut] = Field(default_factory=list)


# ---------- Slice 4: CRUD, flags, SLOs, Bloom ----------
BLOOM_LABELS = {
    1: "Remember", 2: "Understand", 3: "Apply", 4: "Analyse", 5: "Evaluate", 6: "Create",
}
#: The board's own Table 2 groups items as knowledge / understanding / application.
BLOOM_TO_COGNITIVE = {1: "knowledge", 2: "understanding", 3: "application",
                      4: "application", 5: "application", 6: "application"}
COGNITIVE_TO_BLOOM = {"knowledge": {1: 3}, "understanding": {2: 3}, "application": {3: 6}}


class OptionIn(BaseModel):
    label: Optional[str] = None
    text: str
    is_correct: bool = False


class QuestionCreate(BaseModel):
    class_level: int = Field(ge=1, le=12)
    subject: str = Field(min_length=1, max_length=60)
    chapter_no: int = Field(ge=1)
    item_type: Literal["mcq", "short", "long"]
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    bloom_level: int = Field(default=1, ge=1, le=6)
    marks: int = Field(default=1, ge=1, le=50)
    stem_en: Optional[str] = None
    stem_ur: Optional[str] = None
    answer_en: Optional[str] = None
    answer_ur: Optional[str] = None
    options: list[OptionIn] = Field(default_factory=list)
    slo_ids: list[int] = Field(default_factory=list)
    tags: Optional[list[str]] = None
    board: Optional[str] = None
    year: Optional[int] = None
    session: Optional[str] = None
    # R-66: a school-authored question lands approved, so marks that disagree with the governing
    # pattern need an override reason to be saved (see app/marks_guard.py).
    marks_override_reason: Optional[str] = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _check(self):
        if not (self.stem_en or self.stem_ur):
            raise ValueError("A question needs text in at least one language")
        if self.item_type == "mcq":
            if len([o for o in self.options if o.text.strip()]) < 2:
                raise ValueError("An MCQ needs at least two options")
            if len([o for o in self.options if o.is_correct]) != 1:
                raise ValueError("An MCQ needs exactly one correct option")
        return self


class QuestionUpdate(BaseModel):
    """Every field optional: an edit sends only what changed."""

    #: Confirms dropping SLO tags that a class/subject change would orphan (see the PATCH
    #: handler). Without it the change is refused with 409.
    drop_stale_slos: bool = False

    class_level: Optional[int] = Field(default=None, ge=1, le=12)
    subject: Optional[str] = None
    chapter_no: Optional[int] = Field(default=None, ge=1)
    item_type: Optional[Literal["mcq", "short", "long"]] = None
    difficulty: Optional[Literal["easy", "medium", "hard"]] = None
    bloom_level: Optional[int] = Field(default=None, ge=1, le=6)
    marks: Optional[int] = Field(default=None, ge=1, le=50)
    stem_en: Optional[str] = None
    stem_ur: Optional[str] = None
    answer_en: Optional[str] = None
    answer_ur: Optional[str] = None
    options: Optional[list[OptionIn]] = None
    slo_ids: Optional[list[int]] = None
    tags: Optional[list[str]] = None
    board: Optional[str] = None
    year: Optional[int] = None
    session: Optional[str] = None


class FlagIn(BaseModel):
    reason: Literal[
        "wrong_answer", "typo", "off_syllabus", "duplicate", "unclear",
        "inappropriate", "out_of_date", "other",
    ]
    comment: Optional[str] = Field(default=None, max_length=1000)


class FlagOut(BaseModel):
    id: int
    question_id: int
    question_code: str
    reason: str
    comment: Optional[str] = None
    status: str
    resolution: Optional[str] = None
    resolution_note: Optional[str] = None
    reported_by: Optional[str] = None
    resolved_by: Optional[str] = None
    created_at: datetime
    resolved_at: Optional[datetime] = None
    # the question itself, so a reviewer does not have to open another page
    question: Optional[dict] = None


class FlagResolve(BaseModel):
    resolution: Literal["fixed", "kept", "archived"]
    note: Optional[str] = Field(default=None, max_length=1000)
    # a reviewer can apply the correction as part of resolving
    edits: Optional[QuestionUpdate] = None


class SLOOut(BaseModel):
    id: int
    code: str
    class_level: int
    subject: str
    chapter_no: int
    chapter_title: Optional[str] = None
    text_en: str
    text_ur: Optional[str] = None
    cognitive_level: str
    source_dataset: str
    attribution_text: str
    badge: dict


class BloomRow(BaseModel):
    level: int
    label: str
    cognitive_level: str
    count: int
    share: float


class BloomMeter(BaseModel):
    class_level: int
    subject: str
    total: int
    rows: list[BloomRow]
    #: the board's prescribed mix, from the BISE Attock Table of Specifications
    board_target: dict
    board_target_source: str
    verdict: str


class ChapterCount(BaseModel):
    chapter_no: int
    chapter_title: str
    count: int


# ---------- patterns ----------
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


def _clean_email(v: str) -> str:
    v = (v or "").strip().lower()
    if not _EMAIL_RE.match(v):
        raise ValueError("a valid email address is required")
    return v


class CreateSchoolRequest(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    slug: str | None = Field(default=None, max_length=80)
    admin_email: str | None = Field(
        default=None, description="If given, a SchoolAdmin invite is created in the same call"
    )

    _norm_admin_email = field_validator("admin_email")(lambda v: _clean_email(v) if v else v)
    admin_name: str | None = Field(default=None, max_length=200)


class SchoolOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    slug: str
    is_active: bool
    enable_tier_b_pool: bool
    created_at: datetime


class CreateInvitationRequest(BaseModel):
    email: str
    role: Literal["school_admin", "teacher"] = "teacher"
    full_name: str | None = Field(default=None, max_length=200)

    _norm_email = field_validator("email")(_clean_email)


class InvitationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    role: str
    status: str
    created_at: datetime
    expires_at: datetime
    used_at: datetime | None = None
    revoked_at: datetime | None = None


class InvitationCreatedOut(BaseModel):
    """`token` and `invite_url` are returned EXACTLY ONCE, at creation.

    They are not stored in plaintext and cannot be retrieved again — the admin UI
    shows them once with a copy button, and the only recovery is Regenerate.
    """
    id: int
    email: str
    role: str
    token: str
    invite_url: str
    expires_at: datetime
    note: str = (
        "Copy this link now — it is shown only once. Regenerating it invalidates the old one."
    )


class InvitationPreviewOut(BaseModel):
    email: str
    role: str
    school_name: str
    expires_at: datetime


class AcceptInvitationRequest(BaseModel):
    token: str = Field(min_length=10)
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=200)


class PatternBasketOut(BaseModel):
    """One printed sub-question of a real board paper (Q.2, Q.3, ...)."""
    model_config = ConfigDict(from_attributes=True)
    label: str
    chapter_ids: Optional[list[int]] = None
    chapter_quotas: Optional[dict[str, int]] = None
    items_to_set: int
    items_to_attempt: int


class PatternSectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    code: str
    title_en: str
    item_type: str
    section_marks: int
    items_to_set: int
    items_to_attempt: int
    marks_per_item: int
    instruction_en: Optional[str] = None
    baskets: list[PatternBasketOut] = Field(default_factory=list)


class PatternOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    board: str
    class_level: int
    subject: str
    name: str
    total_marks: int
    duration_minutes: int
    practical_marks: int
    practical_note: Optional[str] = None
    status: str
    # --- bibliographic picker metadata (binding requirement) -------------------
    # Together these answer, for every option the teacher sees: which document is
    # this from, what year, and does it still govern the upcoming exam?
    document_name: Optional[str] = None
    document_year: Optional[str] = None
    document_url: Optional[str] = None
    scheme_status: str = "provisional"   # current | superseded | house | provisional
    source_url: Optional[str] = None
    verification_note: Optional[str] = None
    extra_source_urls: Optional[list[str]] = None
    chapter_weightage_pct: Optional[dict[str, int]] = None
    is_default: bool = False
    # section A per-chapter MCQ distribution, straight from the pairing scheme
    mcq_chapter_quotas: Optional[dict[str, int]] = None
    # TOS cognitive split per section; NULL = no published spec, toggle disabled
    cognitive_spec: Optional[dict] = None
    sections: list[PatternSectionOut] = Field(default_factory=list)


# ---------- papers ----------
class PaperQuestionOut(BaseModel):
    sort_order: int
    question_id: int
    code: str
    stem_en: Optional[str] = None
    stem_ur: Optional[str] = None
    answer_en: Optional[str] = None
    options: list[OptionOut] = Field(default_factory=list)
    marks: int
    chapter_no: int
    # which printed sub-question this item belongs to ("Q.2"); empty for a flat section
    block_label: Optional[str] = None
    block_attempt: Optional[int] = None
    tier: str
    source_dataset: str
    attribution_text: str
    upstream_source_name: Optional[str] = None
    #: Slice 2.5. True when this slot's question was purged. The text fields come
    #: back empty in that case — the paper is still viewable, the withdrawn content
    #: is not, in the API response exactly as in the PDF/DOCX/QTI.
    content_removed: bool = False


class PaperSectionOut(BaseModel):
    code: str
    title_en: str
    instruction_en: Optional[str] = None
    items_to_attempt: int
    marks_per_item: int
    section_marks: int
    items: list[PaperQuestionOut] = Field(default_factory=list)
    # Package B: inline note when this section's cognitive split is our inference
    cognitive_note: Optional[str] = None

    @property
    def blocks(self) -> list[str]:
        """Distinct block labels in print order (['Q.2','Q.3','Q.4']), [] if flat."""
        seen: list[str] = []
        for it in self.items:
            if it.block_label and it.block_label not in seen:
                seen.append(it.block_label)
        return seen


class PaperOut(BaseModel):
    id: int
    code: str
    variant_code: Optional[str] = None
    base_paper_id: Optional[int] = None
    chapter_filter: Optional[str] = None
    title_en: str
    school_name: str
    class_level: int
    subject: str
    session_label: Optional[str] = None
    duration_minutes: int
    total_marks: int
    watermark_text: Optional[str] = None
    show_answer_key: bool
    shuffle_seed: int
    pattern_code: str
    pattern_status: str
    created_at: datetime
    contains_tier_a: bool
    contains_tier_b: bool = False
    tier_b_enabled: bool = False
    # Package B: requested vs delivered cognitive split, and the disclosure lines
    cognitive_report: Optional[dict] = None
    cognitive_disclosure: Optional[dict] = None
    sections: list[PaperSectionOut] = Field(default_factory=list)


class VariantRequest(BaseModel):
    """Ask for N more variants of a paper (A–Z, so at most 25 siblings)."""

    count: int = Field(default=2, ge=1, le=26,
                       description="How many new variants to draw. The A–Z scheme caps a "
                                   "family at 26 papers including the base.")


class OverlapEntry(BaseModel):
    question_id: int
    code: str
    also_on: list[str]


class VariantOverlapOut(BaseModel):
    paper_id: int
    code: str
    variant_code: Optional[str] = None
    question_count: int
    unique_count: int
    shared: list[OverlapEntry] = Field(default_factory=list)


class VariantSetOut(BaseModel):
    """The whole family, plus the honest answer to "are they actually different?"."""

    base: PaperOut
    variants: list[PaperOut] = Field(default_factory=list)
    overlap: list[VariantOverlapOut] = Field(default_factory=list)
    fully_disjoint: bool = False
    total_letters_used: int = 0
    letters_remaining: list[str] = Field(default_factory=list)


class GeneratePaperRequest(BaseModel):
    pattern_code: str
    school_name: str = "[ SCHOOL / ACADEMY NAME ]"
    session_label: str = "1st Term Examination"
    watermark_text: Optional[str] = None
    show_answer_key: bool = True
    seed: Optional[int] = None
    chapters: Optional[list[int]] = None   # optional chapter restriction
    # Package B: match the TOS cognitive split (K/U/A). Off by default.
    match_cognitive: bool = False
    cognitive_mode: Literal["strict", "inclusive"] = "inclusive"


class CustomQuestionItem(BaseModel):
    question_id: int
    marks: Optional[int] = None


class CreateCustomPaperRequest(BaseModel):
    board: str = "BISE Lahore"
    class_level: int = 9
    subject: str = "Physics"
    title_en: Optional[str] = None
    school_name: str = "[ SCHOOL / ACADEMY NAME ]"
    session_label: str = "1st Term Examination"
    watermark_text: Optional[str] = None
    show_answer_key: bool = True
    duration_minutes: Optional[int] = None
    questions: list[CustomQuestionItem] = Field(min_length=1)


TokenResponse.model_rebuild()



# ===========================================================================
# Slice 6 — AI generation
# ===========================================================================


class AIGenerateIn(BaseModel):
    """Ask the pipeline for questions.

    `source_kind` decides what the model is allowed to work from:
      * `pdf`  — an uploaded chapter PDF (multipart, field `file`);
      * `text` — the passage pasted into `source_text`;
      * `topic` — nothing. Accepted so the error is explicit and helpful rather than
        a schema rejection, but the pipeline refuses it: with no passage there is
        nothing to ground against, and an ungrounded question is one the model
        invented about a chapter it never read.
    """

    class_level: int = 9
    subject: str = "Physics"
    chapter_no: int = Field(default=1, ge=1, le=30)
    item_type: Literal["mcq", "short", "long"] = "mcq"
    count: int = Field(default=5, ge=1, le=20)
    topic: str = Field(default="", max_length=200)
    source_kind: Literal["topic", "text", "pdf"] = "text"
    source_text: str = ""
    bloom_level: Optional[int] = Field(default=None, ge=1, le=6)
    difficulty: Optional[Literal["easy", "medium", "hard"]] = None


class AIProviderOut(BaseModel):
    """Who is answering — shown in the UI so a teacher always knows."""
    model_config = ConfigDict(from_attributes=True)

    provider: str
    model: str
    is_real_model: bool
    note: str
    judge_model: Optional[str] = None


class AIRejectionOut(BaseModel):
    """One item the pipeline threw away, and why. Never silently dropped."""
    model_config = ConfigDict(from_attributes=True)

    stem: str
    reasons: list[str]


class AIGenerationOut(BaseModel):
    """The audit record for one run."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    provider: str
    model: str
    judge_model: Optional[str] = None
    is_real_model: bool
    source_kind: str
    source_name: Optional[str] = None
    topic: Optional[str] = None
    class_level: int
    subject: str
    chapter_no: int
    item_type: str
    requested_count: int
    produced_count: int
    kept_count: int
    rejected_count: int
    rejected: list[AIRejectionOut] = []
    status: str
    error: Optional[str] = None
    created_at: str
    finished_at: Optional[str] = None
    passage_preview: Optional[str] = None


class AIGenerateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    generation: AIGenerationOut
    drafts: list["QuestionOut"] = []
    provider: AIProviderOut
    judge: AIProviderOut
    #: Shown in the UI so the teacher can see what the model was working from.
    passage: str = ""


class AIDraftOut(BaseModel):
    """A draft awaiting a human, with everything needed to decide."""
    model_config = ConfigDict(from_attributes=True)

    question: "QuestionOut"
    verdict: Optional[str] = None
    verdict_notes: Optional[str] = None
    grounding: Optional[str] = None
    similarity: Optional[float] = None
    generation_id: Optional[int] = None


class AIApproveIn(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    ids: list[int] = Field(default_factory=list, max_length=200)


# ===========================================================================
# Slice 2.5 — takedown (docs/TAKEDOWN.md §4)
# ===========================================================================

class PurgeRequest(BaseModel):
    """Ask for every question from one source to be withdrawn.

    `dry_run` defaults to TRUE on purpose. The dangerous call is the one you make
    without looking, so the safe form of the request is also the shortest one.
    """

    #: Why. This goes into an append-only table that a rights-holder may be shown.
    reason: str = Field(min_length=1, max_length=2000)
    #: Who asked — the rights-holder's name or organisation, not ours.
    requester: str = Field(min_length=1, max_length=200)
    dry_run: bool = True
    #: Optional. Paste the `manifest_hash` from a dry run and the purge is refused
    #: (409) if the world has moved since you looked. This is the difference between
    #: "I removed the twelve items I previewed" and "I removed whatever matched now".
    confirm_manifest_hash: Optional[str] = Field(default=None, max_length=64)


class ReinstateRequest(BaseModel):
    """Reverse a purge. Requires a reason, like the purge did."""

    reason: str = Field(min_length=1, max_length=2000)
    #: Optional. Reinstate only the questions removed by this purge id. Omit it and
    #: every question currently purged for this source comes back.
    purge_id: Optional[int] = None


class SourcePurgeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_id: str
    resolved_source_name: Optional[str] = None
    action: str
    actor_user_id: Optional[int] = None
    actor_email: Optional[str] = None
    reason: str
    requester: Optional[str] = None
    affected_count: int = 0
    manifest_hash: str
    detail: Optional[dict] = None
    created_at: datetime


class QuestionPageOut(BaseModel):
    """One page of the bank. `total` counts the whole filtered set, not this page (D-13)."""
    items: list["QuestionOut"]
    total: int
    offset: int
    limit: int


class PaperEdit(BaseModel):
    """Editable details only. Omitted fields are left alone; an empty string clears an
    optional field. Questions, marks and sections are not editable (D-17)."""
    title_en: Optional[str] = Field(default=None, min_length=1, max_length=250)
    title_ur: Optional[str] = Field(default=None, max_length=250)
    session_label: Optional[str] = Field(default=None, max_length=80)
    school_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    watermark_text: Optional[str] = Field(default=None, max_length=120)
    show_answer_key: Optional[bool] = None
    duration_minutes: Optional[int] = Field(default=None, ge=5, le=300)


class RevisionSummaryOut(BaseModel):
    revision_no: int
    action: str
    note: Optional[str] = None
    created_at: datetime
    actor_email: Optional[str] = None
    content_hash: str
    is_current: bool


class RevisionOut(RevisionSummaryOut):
    snapshot: dict


class RestoreOut(BaseModel):
    applied_fields: list[str]
    not_applied: dict
    new_revision_no: Optional[int] = None
    paper: "PaperOut"


class MarksOverrideIn(BaseModel):
    """Optional body for an approval. Needed only when the marks disagree with the pattern (R-66)."""
    marks_override_reason: str | None = Field(None, max_length=300)
