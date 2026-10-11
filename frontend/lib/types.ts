export const BLOOM_LABELS: Record<number, string> = {
  1: 'Remember',
  2: 'Understand',
  3: 'Apply',
  4: 'Analyse',
  5: 'Evaluate',
  6: 'Create',
};

export type Option = { label: string; text: string; is_correct: boolean };

export type Question = {
  id: number;
  code: string;
  class_level: number;
  subject: string;
  chapter_no: number;
  chapter_title: string | null;
  item_type: 'mcq' | 'short' | 'long';
  language: string;
  difficulty: string;
  bloom_level: number;
  marks: number;
  stem_en: string | null;
  stem_ur: string | null;
  answer_en: string | null;
  options: Option[];
  source_dataset: string;
  source_url: string | null;
  license: string;
  license_url: string | null;
  attribution_text: string;
  ingested_at: string;
  source_type: string;
  tier: 'A' | 'B' | 'C';
  status: string;
  upstream_source_name: string | null;
  board: string | null;
  year: number | null;
  session: string | null;
  tags: string[] | null;
  /** the normalised provenance badge — one vocabulary for UI and PDF */
  badge: Badge;
  /** null = the shared bank; a number = private to that school */
  school_id: number | null;
  /** may the signed-in school change this row? */
  editable: boolean;
  archived: boolean;
  open_flags: number;
  slo_ids: number[];
  slo_codes: string[];
  /** Package B — provenance of each committed tag (board | authored | inferred) */
  slo_sources?: string[];
  /** Slice 8 — each tag as THIS school sees it (school_certified is this school's certification) */
  slo_tags?: SloTag[];
};

// ---------------------------------------------------------------- Slice 4
export type QuestionInput = {
  class_level: number;
  subject: string;
  chapter_no: number;
  item_type: 'mcq' | 'short' | 'long';
  difficulty: 'easy' | 'medium' | 'hard';
  bloom_level: number;
  marks: number;
  stem_en?: string | null;
  stem_ur?: string | null;
  answer_en?: string | null;
  answer_ur?: string | null;
  options?: { label?: string | null; text: string; is_correct: boolean }[];
  slo_ids?: number[];
  tags?: string[] | null;
  board?: string | null;
  year?: number | null;
  session?: string | null;
};

export type FlagReason =
  | 'wrong_answer'
  | 'typo'
  | 'off_syllabus'
  | 'duplicate'
  | 'unclear'
  | 'inappropriate'
  | 'out_of_date'
  | 'other';

export type Flag = {
  id: number;
  question_id: number;
  question_code: string;
  reason: FlagReason;
  comment: string | null;
  status: 'open' | 'resolved' | 'dismissed';
  resolution: 'fixed' | 'kept' | 'archived' | null;
  resolution_note: string | null;
  reported_by: string | null;
  resolved_by: string | null;
  created_at: string;
  resolved_at: string | null;
  question?: {
    id: number;
    code: string;
    item_type: string;
    marks: number;
    class_level: number;
    subject: string;
    chapter_no: number;
    difficulty: string;
    bloom_level: number;
    stem_en: string | null;
    stem_ur: string | null;
    answer_en: string | null;
    options: Option[];
    editable: boolean;
    badge: Badge;
    slo_codes: string[];
    similar: { id: number; code: string; similarity: number; stem: string | null; status: string }[];
  };
};

export type BloomMeter = {
  class_level: number;
  subject: string;
  total: number;
  rows: { level: number; label: string; cognitive_level: string; count: number; share: number }[];
  board_target: Record<string, number>;
  board_target_source: string;
  verdict: string;
};

export type SLO = {
  id: number;
  code: string;
  class_level: number;
  subject: string;
  chapter_no: number;
  chapter_title: string | null;
  text_en: string;
  text_ur: string | null;
  cognitive_level: string;
  source_dataset: string;
  attribution_text: string;
  badge: Badge;
};

export type SloCoverage = {
  total_slos: number;
  covered: number;
  uncovered: number;
  items: { id: number; code: string; chapter_no: number; cognitive_level: string; text_en: string; questions: number }[];
};

export type Badge = {
  label: string;
  tooltip: string;
  link: string | null;
  /** extra obligations, e.g. the CC-BY licence on a board past-paper item */
  secondary: Badge[];
};

export type ImportField = {
  key: string;
  label: string;
  required: boolean;
  help: string;
};

export type ImportRow = {
  row_no: number;
  values: Record<string, string>;
  errors: string[];
  warnings: string[];
  ok: boolean;
};

export type ImportSummary = {
  total: number;
  valid: number;
  invalid: number;
  warnings: number;
  mapped_fields: string[];
  unmapped_required_fields: string[];
  unknown_fields: string[];
  can_import: boolean;
};

export type ImportPreview = {
  filename: string;
  columns: string[];
  suggested_mapping: Record<string, string>;
  mapping: Record<string, string>;
  fields: ImportField[];
  template_url: string;
  rows: ImportRow[];
  summary: ImportSummary;
};

export type ImportResult = {
  imported: number;
  codes: string[];
  warnings: number;
  source_type: string;
  school_id: number;
};

export type LicenseSource = {
  key: string;
  name: string;
  what: string;
  tier: string;
  license: string;
  license_url: string | null;
  source_url: string | null;
  attribution_text: string;
  statement_of_limitation: string;
  question_count: number;
  /** Drafts awaiting human review. Shown on their own line, never counted as held. */
  pending_review_count?: number;
  total_count?: number;
  /** e.g. "UrduMMLU — 1,460 total (50 approved, 1,410 pending review). CC-BY-4.0." */
  summary_line?: string;
  quarantined_count: number;
  licenses_path: string;
  enabled?: boolean | null;
  last_disclaimer_accepted_at?: string | null;
};

export type LicensesResponse = {
  sources: LicenseSource[];
  excluded_sources: { key: string; name: string; reason: string; source_url?: string }[];
  last_reviewed?: string | null;
  note?: string | null;
  statement_of_limitation?: string | null;
};

export type TierBState = {
  enabled: boolean;
  active: boolean;
  required_version: string;
  accepted_version: string | null;
  accepted_at: string | null;
  accepted_by: number | null;
  needs_reacceptance: boolean;
  disclaimer: { title: string; text: string; version: string };
  question_count: number;
  uses_recorded: number;
};

export type ChapterCount = { chapter_no: number; chapter_title: string; count: number };

export type PatternBasket = {
  label: string;
  chapter_ids: number[] | null;
  chapter_quotas: Record<string, number> | null;
  items_to_set: number;
  items_to_attempt: number;
};

export type PatternSection = {
  code: string;
  title_en: string;
  item_type: string;
  section_marks: number;
  items_to_set: number;
  items_to_attempt: number;
  marks_per_item: number;
  instruction_en: string | null;
  /** printed sub-questions: Q.2/Q.3/Q.4 for short answers, Q.5–Q.7 for long */
  baskets: PatternBasket[];
};

/** current = governs the upcoming exam · superseded = real document, earlier scheme ·
 *  house = not a board scheme at all. */
export type SchemeStatus = 'current' | 'superseded' | 'house' | 'provisional';

export type Pattern = {
  id: number;
  code: string;
  board: string;
  class_level: number;
  subject: string;
  name: string;
  total_marks: number;
  duration_minutes: number;
  practical_marks: number;
  /** why practical marks sit outside this paper */
  practical_note: string | null;
  status: string;
  /** bibliographic picker metadata — which document, which year, still current? */
  document_name: string | null;
  document_year: string | null;
  document_url: string | null;
  scheme_status: SchemeStatus;
  source_url: string | null;
  /** plain-language explanation of how far the pattern has been verified */
  verification_note: string | null;
  extra_source_urls: string[] | null;
  chapter_weightage_pct: Record<string, number> | null;
  mcq_chapter_quotas: Record<string, number> | null;
  /** the pattern the dashboard pre-selects (set by the product owner) */
  is_default: boolean;
  sections: PatternSection[];
  cognitive_spec?: CognitiveSpec;
};

export type PaperItem = {
  sort_order: number;
  question_id: number;
  code: string;
  stem_en: string | null;
  stem_ur: string | null;
  answer_en: string | null;
  options: Option[];
  marks: number;
  chapter_no: number;
  /** printed sub-question this item belongs to ("Q.2"); null for a flat section */
  block_label: string | null;
  /** "attempt any N of M" within this block */
  block_attempt: number | null;
  tier: string;
  source_dataset: string;
  attribution_text: string;
  upstream_source_name: string | null;
  /** true once the item's source has been withdrawn (takedown); the text is no longer held */
  content_removed?: boolean;
};

/** Package B — TOS cognitive split for one section (items per level). */
export type CognitiveSplit = { K: number; U: number; A: number };

export type CognitiveSpec = {
  source: string;
  sections: Record<string, CognitiveSplit>;
} | null;

/** Package B — what the cognitive matching did for one section of one paper. */
export type CognitiveSectionReport = {
  code: string;
  requested: CognitiveSplit;
  delivered: CognitiveSplit;
  matched: number;
  total: number;
  fell_back: number;
  swaps: number;
  sources: { board: number; authored: number; inferred: number };
  fallback_codes: string[];
  line: string;
  summary: string;
  skipped?: boolean;
};

export type CognitiveReport = {
  applied: boolean;
  tos: string;
  mode: 'strict' | 'inclusive';
  reason?: string;
  sections: CognitiveSectionReport[];
  classified: number;
  inferred: number;
  warnings: string[];
} | null;

export type CognitiveDisclosure = {
  lead: string | null;
  lines: string[];
  section_notes: Record<string, string>;
  all_inferred: boolean;
} | null;

export type PaperSection = {
  code: string;
  title_en: string;
  cognitive_note?: string | null;
  instruction_en: string | null;
  items_to_attempt: number;
  marks_per_item: number;
  section_marks: number;
  items: PaperItem[];
};

export type Paper = {
  cognitive_report?: CognitiveReport;
  cognitive_disclosure?: CognitiveDisclosure;
  id: number;
  code: string;
  /** "A" … "Z" for a paper in a variant family; null for a one-off paper. */
  variant_code: string | null;
  /** Set on a variant: the id of the base paper it is a sibling of. */
  base_paper_id: number | null;
  /** "1,2,3" when the teacher restricted the paper to those chapters. */
  chapter_filter: string | null;
  title_en: string;
  school_name: string;
  class_level: number;
  subject: string;
  session_label: string | null;
  duration_minutes: number;
  total_marks: number;
  watermark_text: string | null;
  show_answer_key: boolean;
  shuffle_seed: number;
  pattern_code: string;
  pattern_status: string;
  created_at: string;
  contains_tier_a: boolean;
  sections: PaperSection[];
};

// --------------------------------------------------------------------------- Slice 5
/** How much a variant actually differs from its siblings. */
export type VariantOverlap = {
  paper_id: number;
  code: string;
  variant_code: string | null;
  question_count: number;
  unique_count: number;
  shared: { question_id: number; code: string; also_on: string[] }[];
};

export type VariantSet = {
  base: Paper;
  variants: Paper[];
  overlap: VariantOverlap[];
  fully_disjoint: boolean;
  total_letters_used: number;
  letters_remaining: string[];
};

// --------------------------------------------------------------------------- Slice 2
export type Role = 'super_admin' | 'school_admin' | 'teacher' | 'student';

/** The signed-in user. `school_id` is null only for the platform SuperAdmin. */
export type SessionUser = {
  id: number;
  email: string;
  full_name: string;
  role: Role;
  school_id: number | null;
  school_name: string;
};

export type LoginResponse = {
  access_token: string;
  token_type: string;
  /** field name kept from Slice 1 for compatibility; it is "the current user" */
  teacher: SessionUser;
  /** where this role should land: /super, /admin or /teacher */
  landing: string;
};

export type School = {
  id: number;
  name: string;
  slug: string;
  is_active: boolean;
  enable_tier_b_pool: boolean;
  created_at: string;
};

export type AdminUser = {
  id: number;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  last_login_at: string | null;
};

export type InvitationStatus = 'pending' | 'redeemed' | 'revoked' | 'expired';

export type Invitation = {
  id: number;
  email: string;
  role: Role;
  status: InvitationStatus;
  created_at: string;
  expires_at: string;
  used_at: string | null;
  revoked_at: string | null;
};

/** The one and only time the plaintext token ever leaves the server. */
export type InvitationCreated = {
  id: number;
  email: string;
  role: Role;
  token: string;
  invite_url: string;
  expires_at: string;
  note: string;
};

export type InvitationPreview = {
  email: string;
  role: Role;
  school_name: string;
  expires_at: string;
};

export type AdminSummary = {
  school: { id: number; name: string; slug: string; enable_tier_b_pool: boolean };
  counts: { teachers: number; students: number; papers: number; questions: number };
};

export type AuditRow = {
  id: number;
  at: string;
  action: string;
  school_id: number | null;
  actor: string | null;
  entity: string | null;
  entity_id: string | null;
};


// ===========================================================================
// Slice 6 — AI generation
// ===========================================================================

/** Which provider would answer right now, and whether it is a real language model. */
export interface AIProvider {
  provider: string;
  model: string;
  is_real_model: boolean;
  note: string;
  judge_model: string | null;
}

/** One item the pipeline threw away — shown with its reasons, never silently dropped. */
export interface AIRejection {
  stem: string;
  reasons: string[];
}

/** The audit record for one generation run. */
export interface AIGeneration {
  id: number;
  provider: string;
  model: string;
  judge_model: string | null;
  is_real_model: boolean;
  source_kind: string;
  source_name: string | null;
  topic: string | null;
  class_level: number;
  subject: string;
  chapter_no: number;
  item_type: string;
  requested_count: number;
  produced_count: number;
  kept_count: number;
  rejected_count: number;
  rejected: AIRejection[];
  status: string;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  passage_preview: string | null;
}

export interface AIGenerateResult {
  generation: AIGeneration;
  drafts: Question[];
  provider: AIProvider;
  judge: AIProvider;
  passage: string;
}

/** A draft awaiting a human, with the evidence needed to decide. */
export interface AIDraft {
  question: Question;
  verdict: string | null;
  verdict_notes: string | null;
  grounding: string | null;
  similarity: number | null;
  generation_id: number | null;
}

/** Package B — one row of the SLO tag review queue (/admin/review). */
export type SloTagRow = {
  proposal_id: number;
  code: string;
  item_type: string;
  chapter_no: number;
  tier: string;
  source_type: string;
  stem_ur: string | null;
  stem_en: string | null;
  options: { label: string; text: string; is_correct: boolean }[];
  pool: 'tier_a' | 'authored';
  /** proposal = the heuristic had a cue; manual = it did not, and a person classifies it */
  group: 'proposal' | 'manual';
  slo_source: 'board' | 'authored' | 'inferred';
  proposed_level: 'K' | 'U' | 'A' | null;
  proposed_slo: { id: number; code: string; text_en: string; level: string } | null;
  confidence: number | null;
  basis: string;
  state: 'pending' | 'confirmed' | 'overridden' | 'assigned' | 'skipped' | 'ambiguous';
  final_level: 'K' | 'U' | 'A' | null;
  final_slo: { id: number; code: string; text_en: string; level: string } | null;
  committed: boolean;
};

/** Package B — summary counts for the SLO tag review queue. */
export type SloTagSummary = {
  tier_a: {
    proposed: number; ambiguous: number; tagged: number; undecided: number;
    avg_confidence: number | null; avg_confidence_tagged: number | null;
    levels: Record<'K' | 'U' | 'A', number>;
  };
  authored: {
    proposed: number; ambiguous: number; tagged: number;
    avg_confidence: number | null; avg_confidence_tagged: number | null;
    levels: Record<'K' | 'U' | 'A', number>;
  };
  totals: { tier_a: number; authored: number };
  untagged: number;
  decided: number;
  total: number;
};

// ---------------------------------------------------------------- Slice 7
/** One page of the bank. `total` counts the whole filtered set, not this page (D-13). */
export type QuestionPage = { items: Question[]; total: number; offset: number; limit: number };

export type RevisionAction = 'baseline' | 'create' | 'export' | 'edit' | 'restore';

export type RevisionSummary = {
  revision_no: number;
  action: RevisionAction;
  note: string | null;
  created_at: string;
  actor_email: string | null;
  content_hash: string;
  is_current: boolean;
};

export type RevisionDetail = RevisionSummary & {
  snapshot: {
    meta: Record<string, string | number | boolean | null>;
    sections: {
      code: string;
      title_en: string;
      items: { question_id: number; code: string | null; marks: number; position: number }[];
    }[];
  };
};

export type MetaChange = { field: string; from: unknown; to: unknown; editable: boolean };

export type RevisionDiff = {
  from: string;
  to: string;
  identical: boolean;
  meta_changes: MetaChange[];
  items_added: { question_id: number; code: string | null; section: string }[];
  items_removed: { question_id: number; code: string | null; section: string }[];
  items_moved: { question_id: number; code: string | null; from_position: number; to_position: number }[];
  sections_from: string[];
  sections_to: string[];
  structure_changed: boolean;
};

export type PaperEditInput = {
  title_en?: string;
  title_ur?: string | null;
  session_label?: string | null;
  school_name?: string;
  watermark_text?: string | null;
  show_answer_key?: boolean;
  duration_minutes?: number;
};

export type RestoreResult = {
  applied_fields: string[];
  not_applied: {
    structure_changed: boolean;
    items_added: unknown[];
    items_removed: unknown[];
    items_moved: unknown[];
  };
  new_revision_no: number | null;
  paper: Paper;
};

export type AnalyticsPayload = {
  generated_at: string;
  school: string;
  bank: { visible: number; shared: number; own: number; archived_own: number };
  heatmap: {
    chapters: { chapter_no: number; title: string }[];
    bloom_levels: { level: number; label: string }[];
    cells: number[][];
    max: number;
  };
  usage: {
    papers: number;
    questions_used: number;
    never_used: number;
    top: { id: number; code: string; chapter_no: number; item_type: string; usage_count: number;
           last_used_at: string | null; shared: boolean }[];
  };
  teachers: {
    user_id: number;
    full_name: string;
    email: string;
    role: string;
    papers_created: number;
    papers_exported: number;
    last_paper_at: string | null;
    flags_raised: number;
    questions_authored: number;
  }[];
};

export type DuplicateBrief = {
  id: number;
  code: string;
  chapter_no: number;
  item_type: string;
  stem: string;
  is_urdu: boolean;
  source_type: string;
  tier: string;
  status: string;
  shared: boolean;
  editable: boolean;
  archived?: boolean;
  options: { label: string; text: string; is_correct: boolean }[];
};

export type DuplicateQueue = {
  threshold: number;
  open: { low: DuplicateBrief; high: DuplicateBrief; similarity: number }[];
  open_total: number;
  decided_total: number;
  decided: {
    low: DuplicateBrief;
    high: DuplicateBrief;
    similarity: number | null;
    decision: { decision: string; note: string | null; actor_email: string | null; at: string | null };
  }[];
};

export type SuperSource = {
  source_id: string;
  name: string;
  match_basis: 'registry' | 'database';
  tier: string | null;
  live_count: number;
  quarantined_count: number;
  purged_count: number;
  values: string[];
  last_action: string | null;
  last_action_at: string | null;
};

export type PurgeResult = {
  action: 'dry_run' | 'purge' | 'reinstate';
  dry_run: boolean;
  purge_id: number;
  created_at: string;
  source_id: string;
  resolved_source_name: string;
  match_basis: string;
  reason: string;
  requester: string | null;
  affected_count: number;
  question_ids: number[];
  by_status: Record<string, number>;
  already_purged: number;
  papers_referencing: number;
  paper_ids: number[];
  papers_exported?: number;
  slots_marked_source_removed?: number;
  slots_restored?: number;
  manifest_hash: string;
  reversible: boolean;
  reverse_with: string;
};

export type SourcePurgeRow = {
  id: number;
  source_id: string;
  resolved_source_name: string;
  action: 'dry_run' | 'purge' | 'reinstate';
  actor_email: string;
  reason: string;
  requester: string | null;
  affected_count: number;
  manifest_hash: string;
  created_at: string;
  detail: Record<string, unknown> | null;
};

// ---------------------------------------------------------------- Slice 8
export type SloTag = {
  slo_id: number;
  code: string;
  /** this school's view: board | authored | school_certified | inferred */
  source: 'board' | 'authored' | 'school_certified' | 'inferred';
  /** the stored tag's provenance, before any school's certification */
  base_source: string;
};

export type QuestionSloTag = SloTag & {
  certified: boolean;
  certified_by: string | null;
  certified_at: string | null;
  certifiable: boolean;
  decertifiable: boolean;
};

export type QuestionSloState = {
  question_id: number;
  school_name: string;
  tags: QuestionSloTag[];
};

// ---- platform review queue (R-53): global drafts, SuperAdmin only ----
export interface PlatformReviewItem {
  id: number;
  code: string;
  subject: string | null;
  class_level: number;
  /** true when the class is not 9-12: the draft cannot be approved until a class is set */
  unassigned: boolean;
  /** shown on the row when unassigned */
  flag: string | null;
  /** class-policy hold: primary (ungraded), needs_passage, us_benchmark, or null */
  policy?: 'primary' | 'needs_passage' | 'us_benchmark' | null;
  policy_label?: string | null;
  curriculum_scope?: string | null;
  source_dataset: string;
  source_type: string;
  tier: string | null;
  board: string | null;
  year: number | null;
  upstream_source_name: string | null;
  source_note: string | null;
  license: string;
  batch: string | null;
  stem: string;
  status: string;
  options?: { label: string; text: string; is_correct: boolean }[];
  answer_ur?: string | null;
  answer_en?: string | null;
  stem_en?: string | null;
}

export interface PlatformReviewPage {
  page: number;
  page_size: number;
  total: number;
  pages: number;
  items: PlatformReviewItem[];
}

export interface PlatformReviewSummary {
  pending: number;
  unassigned: number;
  by_source_dataset: Record<string, number>;
  by_source_type: Record<string, number>;
  policy?: { primary: number; needs_passage: number; us_benchmark: number };
}
