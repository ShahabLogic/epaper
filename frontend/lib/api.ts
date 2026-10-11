import type { SloTagRow, SloTagSummary } from '@/lib/types';
/**
 * All requests use RELATIVE urls on purpose.
 * next.config.js rewrites /api/* -> the FastAPI service inside the sandbox, because
 * the user's browser is not the sandbox and cannot reach 127.0.0.1.
 */
/**
 * Base URL of the API. Empty in local development (the Next server proxies /api to BACKEND_URL).
 * On Vercel (or any split deployment) set NEXT_PUBLIC_API_URL=https://your-api.example.com before
 * `next build`: Next inlines NEXT_PUBLIC_* values at build time, so changing it needs a rebuild.
 */
export const API_BASE: string = (process.env.NEXT_PUBLIC_API_URL ?? '').replace(/\/+$/, '');

/** Absolute URL for an API path such as `/api/papers/1/pdf`. Every request and link goes through it. */
export function apiUrl(path: string): string {
  // Already absolute (a link built by apiUrl, or an external URL): leave it alone, so it is never prefixed twice.
  if (/^https?:\/\//.test(path)) return path;
  return `${API_BASE}${path}`;
}

import type {
  AIDraft,
  AIGenerateResult,
  AIGeneration,
  AIProvider,
  VariantSet,
  AdminSummary,
  AdminUser,
  AuditRow,
  ChapterCount,
  BloomMeter,
  Flag,
  FlagReason,
  ImportPreview,
  ImportResult,
  Invitation,
  InvitationCreated,
  InvitationPreview,
  LicenseSource,
  LicensesResponse,
  LoginResponse,
  Paper,
  Pattern,
  Question,
  QuestionInput,
  School,
  SLO,
  SloCoverage,
  SessionUser,
  TierBState,
  AnalyticsPayload,
  DuplicateQueue,
  PaperEditInput,
  PurgeResult,
  QuestionPage,
  RestoreResult,
  RevisionDetail,
  RevisionDiff,
  RevisionSummary,
  SourcePurgeRow,
  SuperSource,
  QuestionSloState,
  PlatformReviewItem,
  PlatformReviewPage,
  PlatformReviewSummary,
} from './types';

const TOKEN_KEY = 'rsp_token';
const USER_KEY = 'rsp_user';
const LANDING_KEY = 'rsp_landing';

export const auth = {
  get token(): string | null {
    if (typeof window === 'undefined') return null;
    return window.localStorage.getItem(TOKEN_KEY);
  },
  get user(): SessionUser | null {
    if (typeof window === 'undefined') return null;
    const raw = window.localStorage.getItem(USER_KEY);
    return raw ? (JSON.parse(raw) as SessionUser) : null;
  },
  /** Slice-1 name kept so existing pages compile unchanged. */
  get teacher(): SessionUser | null {
    return this.user;
  },
  get landing(): string | null {
    if (typeof window === 'undefined') return null;
    return window.localStorage.getItem(LANDING_KEY);
  },
  save(token: string, user: SessionUser, landing = '/dashboard') {
    window.localStorage.setItem(TOKEN_KEY, token);
    window.localStorage.setItem(USER_KEY, JSON.stringify(user));
    window.localStorage.setItem(LANDING_KEY, landing);
  },
  clear() {
    window.localStorage.removeItem(TOKEN_KEY);
    window.localStorage.removeItem(USER_KEY);
    window.localStorage.removeItem(LANDING_KEY);
  },
};

class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** Multipart uploads: never set Content-Type — the browser adds the boundary. */
/**
 * A 401 on an authenticated call means the token is gone, expired, or was never valid. The
 * session is cleared and the user is sent to sign in, instead of a page that keeps rendering
 * with an error where its data should be. The sign-in call itself is excluded: a wrong password
 * must show its own message, not bounce the page.
 */
function endSessionIfUnauthorised(path: string, status: number, tokenUsed: string | null): void {
  if (status !== 401 || !tokenUsed) return;
  if (path.startsWith('/api/auth/login')) return;
  // A 401 from a request sent with an OLD token can arrive after the user has already signed in
  // again (another tab, or a slow request still in flight). It must not wipe the new session:
  // only the token that is stored now may end it.
  if (auth.token !== tokenUsed) return;
  auth.clear();
  if (typeof window !== 'undefined' && !window.location.pathname.startsWith('/login')) {
    window.location.href = '/login?expired=1';
  }
}

async function requestForm<T>(path: string, form: FormData): Promise<T> {
  const headers = new Headers();
  const token = auth.token;
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const res = await fetch(apiUrl(path), { method: 'POST', body: form, headers });
  if (!res.ok) {
    endSessionIfUnauthorised(path, res.status, token);
    let detail: unknown = res.statusText;
    try {
      const body = await res.json();
      detail = (body as { detail?: unknown }).detail ?? detail;
    } catch {
      /* keep statusText */
    }
    const message =
      typeof detail === 'string'
        ? detail
        : detail && typeof detail === 'object' && 'message' in detail
          ? String((detail as { message: unknown }).message)
          : `Request failed (${res.status})`;
    throw new ApiError(res.status, message);
  }
  return (await res.json()) as T;
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set('Content-Type', 'application/json');
  const token = auth.token;
  if (token) headers.set('Authorization', `Bearer ${token}`);

  const res = await fetch(apiUrl(path), { ...init, headers });
  if (!res.ok) {
    endSessionIfUnauthorised(path, res.status, token);
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export { ApiError };

/**
 * Authenticated file download.
 *
 * A plain `<a href="/api/...">` navigation sends no Authorization header, so every
 * download endpoint answered 401 "Not authenticated" when clicked (found in the Slice 7
 * walkthrough: PDF, DOCX, QTI and the import template all failed). Downloads therefore
 * fetch with the token and hand the browser a blob. `openInTab` opens the PDF inline.
 */
export async function downloadAuthed(
  path: string,
  filename: string,
  opts: { openInTab?: boolean } = {},
): Promise<void> {
  const headers = new Headers();
  const token = auth.token;
  if (token) headers.set('Authorization', `Bearer ${token}`);
  // Open the tab synchronously (inside the click) so a popup blocker does not eat it.
  const tab = opts.openInTab ? window.open('', '_blank') : null;
  try {
    const res = await fetch(apiUrl(path), { headers });
    if (!res.ok) {
      endSessionIfUnauthorised(path, res.status, token);
      let detail: string = res.statusText;
      try {
        const body = await res.json();
        detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
      } catch {
        /* keep statusText */
      }
      throw new ApiError(res.status, detail);
    }
    const href = URL.createObjectURL(await res.blob());
    if (tab) {
      tab.location.href = href;
    } else {
      const a = document.createElement('a');
      a.href = href;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
    }
    window.setTimeout(() => URL.revokeObjectURL(href), 60_000);
  } catch (err) {
    tab?.close();
    throw err;
  }
}

export type MeterFilters = {
  item_type?: string;
  chapter_no?: number;
  slo_code?: string;
  bloom_level?: number;
  ownership?: 'all' | 'mine' | 'shared';
};

function meterQuery(class_level: number, subject: string, f: MeterFilters): string {
  const qs = new URLSearchParams({ class_level: String(class_level), subject });
  if (f.item_type) qs.set('item_type', f.item_type);
  if (f.chapter_no) qs.set('chapter_no', String(f.chapter_no));
  if (f.slo_code) qs.set('slo_code', f.slo_code);
  if (f.bloom_level) qs.set('bloom_level', String(f.bloom_level));
  if (f.ownership && f.ownership !== 'all') qs.set('ownership', f.ownership);
  return qs.toString();
}

export type PublicConfig = {
  app_env: string;
  demo_accounts: { label: string; email: string; password: string; note: string }[];
};

export const api = {
  config: () => request<PublicConfig>('/api/config'),

  // ------------------------------------------------------------------ auth
  login: (email: string, password: string) =>
    request<LoginResponse>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),

  me: () => request<SessionUser>('/api/auth/me'),

  // ------------------------------------------------------- question bank
  questions: (
    params: {
      class_level?: number;
      subject?: string;
      chapter_no?: number;
      item_type?: string;
      bloom_level?: number;
      slo_code?: string;
      ownership?: 'all' | 'mine' | 'shared';
      include_archived?: boolean;
    } = {},
  ) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') q.set(k, String(v));
    });
    return request<Question[]>(`/api/questions?${q.toString()}`);
  },

  // R-66: distinct marks in the visible bank, so the marks filter never hardcodes a list.
  markValues: () => request<number[]>('/api/questions/mark-values'),

  /** Subjects with visible questions in one class (Part I cascade). */
  subjects: (class_level: number) =>
    request<string[]>(`/api/questions/subjects?class_level=${class_level}`),

  /** Topics in a class and subject, narrowed to one chapter when given (Part I cascade). */
  topics: (class_level: number, subject: string, chapter_no?: number) => {
    const q = new URLSearchParams({ class_level: String(class_level), subject });
    if (chapter_no !== undefined) q.set('chapter_no', String(chapter_no));
    return request<string[]>(`/api/questions/topics?${q.toString()}`);
  },

  chapters: (class_level = 9, subject = 'Physics') =>
    request<ChapterCount[]>(
      `/api/questions/chapters?class_level=${class_level}&subject=${encodeURIComponent(subject)}`,
    ),

  // ------------------------------------------------------------ patterns
  patterns: () => request<Pattern[]>('/api/patterns'),

  // -------------------------------------------------------------- papers
  generate: (payload: {
    pattern_code: string;
    school_name: string;
    session_label: string;
    watermark_text?: string;
    show_answer_key: boolean;
    seed?: number;
    match_cognitive?: boolean;
    cognitive_mode?: 'strict' | 'inclusive';
  }) => request<Paper>('/api/papers/generate', { method: 'POST', body: JSON.stringify(payload) }),

  customPaper: (payload: {
    board: string;
    class_level: number;
    subject: string;
    title_en?: string;
    school_name: string;
    session_label: string;
    watermark_text?: string;
    show_answer_key: boolean;
    duration_minutes?: number;
    questions: { question_id: number; marks?: number }[];
  }) => request<Paper>('/api/papers/custom', { method: 'POST', body: JSON.stringify(payload) }),


  papers: () => request<Paper[]>('/api/papers'),

  paper: (id: number) => request<Paper>(`/api/papers/${id}`),

  pdfUrl: (id: number) => apiUrl(`/api/papers/${id}/pdf`),
  docxUrl: (id: number) => apiUrl(`/api/papers/${id}/docx`),
  qtiUrl: (id: number) => apiUrl(`/api/papers/${id}/qti`),
  variants: (id: number) => request<VariantSet>(`/api/papers/${id}/variants`),
  createVariants: (id: number, count: number) =>
    request<VariantSet>(`/api/papers/${id}/variants`, {
      method: 'POST',
      body: JSON.stringify({ count }),
    }),

  // ----------------------------------------------------------------- Slice 6: AI
  aiProviders: () => request<{ provider: AIProvider; judge: AIProvider; is_real_model: boolean; dedupe_threshold: number }>(
    '/api/ai/providers',
  ),

  aiGenerate: (payload: {
    class_level: number;
    subject: string;
    chapter_no: number;
    item_type: string;
    count: number;
    topic?: string;
    source_kind: string;
    source_text: string;
  }) => request<AIGenerateResult>('/api/ai/generate', { method: 'POST', body: JSON.stringify(payload) }),

  aiGenerateFromPdf: (form: FormData) =>
    requestForm<AIGenerateResult>('/api/ai/generate/upload', form),

  aiDrafts: (generationId?: number) =>
    request<AIDraft[]>(`/api/ai/drafts${generationId ? `?generation_id=${generationId}` : ''}`),

  aiApprove: (id: number) => request<Question>(`/api/ai/drafts/${id}/approve`, { method: 'POST' }),

  aiApproveMany: (ids: number[]) =>
    request<Question[]>('/api/ai/drafts/approve', { method: 'POST', body: JSON.stringify({ ids }) }),

  aiReject: (id: number) =>
    request<void>(`/api/ai/drafts/${id}`, { method: 'DELETE' }).then(() => undefined),

  aiGenerations: () => request<AIGeneration[]>('/api/ai/generations'),

  // ------------------------------------------------------- platform (super)
  superSchools: () => request<School[]>('/api/super/schools'),

  superCreateSchool: (payload: { name: string; slug?: string; admin_email?: string; admin_name?: string }) =>
    request<School>('/api/super/schools', { method: 'POST', body: JSON.stringify(payload) }),

  superInviteAdmin: (schoolId: number, payload: { email: string; role?: string; full_name?: string }) =>
    request<InvitationCreated>(`/api/super/schools/${schoolId}/invitations`, {
      method: 'POST',
      body: JSON.stringify({ role: 'school_admin', ...payload }),
    }),

  superSchoolUsers: (schoolId: number) => request<AdminUser[]>(`/api/super/schools/${schoolId}/users`),

  superStats: () =>
    request<{ schools: number; users: number; global_questions: number; papers: number }>('/api/super/stats'),

  superAudit: (limit = 50) => request<AuditRow[]>(`/api/super/audit?limit=${limit}`),

  // ------------------------------------------- platform review queue (R-53, global drafts only)
  superReviewSummary: () => request<PlatformReviewSummary>('/api/super/review/summary'),
  superReviewQueue: (params: {
    page?: number;
    source_dataset?: string;
    source_type?: string;
    subject?: string;
    class_level?: number;
    unassigned?: boolean;
    pool?: 'primary' | 'class';
    needs_passage?: boolean;
    exclude_non_pakistani?: boolean;
  }) => {
    const q = new URLSearchParams();
    const { exclude_non_pakistani, ...rest } = params;
    Object.entries(rest).forEach(([k, v]) => {
      if (v !== undefined && v !== '' && v !== false) q.set(k, String(v));
    });
    // The server default is ON. `false` must be sent explicitly or it would be dropped above.
    if (exclude_non_pakistani !== undefined) q.set('exclude_non_pakistani', String(exclude_non_pakistani));
    return request<PlatformReviewPage>(`/api/super/review/queue?${q.toString()}`);
  },
  superReviewDetail: (id: number) => request<PlatformReviewItem>(`/api/super/review/${id}`),
  superReviewApprove: (id: number, payload: { class_level?: number; curriculum_reason?: string } = {}) =>
    request<PlatformReviewItem>(`/api/super/review/${id}/approve`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  superReviewReject: (id: number, reason: string) =>
    request<PlatformReviewItem>(`/api/super/review/${id}/reject`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),
  superReviewSkip: (id: number) =>
    request<{ id: number; status: string; skipped: boolean }>(`/api/super/review/${id}/skip`, { method: 'POST' }),
  superReviewSetClass: (id: number, class_level: number) =>
    request<PlatformReviewItem>(`/api/super/review/${id}/class`, {
      method: 'PATCH',
      body: JSON.stringify({ class_level }),
    }),
  superReviewBulkApprove: (payload: {
    source_dataset?: string;
    source_type?: string;
    subject?: string;
    class_level?: number;
    spot_check_n: number;
    spot_check_threshold?: number;
    seed?: number;
  }) =>
    request<{
      approved_count: number;
      held_count: number;
      held_ids: number[];
      held_codes: string[];
      unassigned_not_approved: number;
      held_by_class_policy: { primary: number; needs_passage: number; us_benchmark: number };
    }>('/api/super/review/bulk/approve', { method: 'POST', body: JSON.stringify(payload) }),
  superReviewBulkAssignClass: (payload: {
    class_level: number;
    question_ids?: number[];
    source_dataset?: string;
    source_type?: string;
    subject?: string;
    reason?: string;
  }) =>
    request<{
      assigned_count: number;
      class_level: number;
      assigned_codes: string[];
      skipped_by_class_policy: { primary: number; needs_passage: number };
      not_eligible_requested: number | null;
    }>('/api/super/review/bulk/assign-class', { method: 'POST', body: JSON.stringify(payload) }),
  superReviewExportAudit: (month: string) =>
    downloadAuthed(`/api/super/review/export-audit?month=${encodeURIComponent(month)}`, `platform-review-audit-${month}.csv`),

  // --------------------------------------------------- school admin (tenant)
  adminSummary: () => request<AdminSummary>('/api/admin/summary'),

  adminUsers: () => request<AdminUser[]>('/api/admin/users'),

  adminInvite: (payload: { email: string; role?: 'school_admin' | 'teacher'; full_name?: string }) =>
    request<InvitationCreated>('/api/admin/invitations', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  adminInvitations: () => request<Invitation[]>('/api/admin/invitations'),

  adminRegenerate: (id: number) =>
    request<InvitationCreated>(`/api/admin/invitations/${id}/regenerate`, { method: 'POST' }),

  adminRevoke: (id: number) =>
    request<Invitation>(`/api/admin/invitations/${id}/revoke`, { method: 'POST' }),

  adminAudit: (limit = 50) => request<AuditRow[]>(`/api/admin/audit?limit=${limit}`),

  // ------------------------------------------- Tier B pool (SchoolAdmin only)
  tierBState: () => request<TierBState>('/api/admin/tier-b'),

  tierBSources: () => request<{ sources: LicenseSource[] }>('/api/admin/sources'),

  tierBEnable: (disclaimer_version: string, acknowledged: boolean) =>
    request<TierBState>('/api/admin/tier-b/enable', {
      method: 'POST',
      body: JSON.stringify({ disclaimer_version, acknowledged }),
    }),

  tierBDisable: () => request<TierBState>('/api/admin/tier-b/disable', { method: 'POST' }),

  // ------------------------------------------------- Slice 4: CRUD + tags
  createQuestion: (payload: QuestionInput) =>
    request<Question>('/api/questions', { method: 'POST', body: JSON.stringify(payload) }),

  updateQuestion: (id: number, payload: Partial<QuestionInput>) =>
    request<Question>(`/api/questions/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  archiveQuestion: (id: number) =>
    request<{ archived: boolean; code: string; note: string }>(`/api/questions/${id}`, {
      method: 'DELETE',
    }),

  restoreQuestion: (id: number) =>
    request<Question>(`/api/questions/${id}/restore`, { method: 'POST' }),

  duplicateQuestion: (id: number) =>
    request<Question>(`/api/questions/${id}/duplicate`, { method: 'POST' }),

  similarQuestions: (id: number) =>
    request<{ id: number; code: string; similarity: number; stem: string | null; chapter_no: number; status: string }[]>(
      `/api/questions/${id}/similar`,
    ),

  flagQuestion: (id: number, payload: { reason: FlagReason; comment?: string }) =>
    request<Flag>(`/api/questions/${id}/flag`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  questionFlags: (id: number) => request<Flag[]>(`/api/questions/${id}/flags`),
  // Slice 8: per-school certification of an inferred SLO tag
  questionSlos: (id: number) => request<QuestionSloState>(`/api/questions/${id}/slos`),
  certifySlo: (id: number, code: string) =>
    request<QuestionSloState>(`/api/questions/${id}/slos/${encodeURIComponent(code)}/certify`, { method: 'POST' }),
  decertifySlo: (id: number, code: string) =>
    request<QuestionSloState>(`/api/questions/${id}/slos/${encodeURIComponent(code)}/decertify`, { method: 'POST' }),

  // Both meters take the bank's filters, so they describe the same set the pager counts.
  bloomMeter: (class_level = 9, subject = 'Physics', filters: MeterFilters = {}) =>
    request<BloomMeter>(`/api/questions/bloom?${meterQuery(class_level, subject, filters)}`),

  slos: (class_level = 9, subject = 'Physics', chapter_no?: number) => {
    const qs = new URLSearchParams({ class_level: String(class_level), subject });
    if (chapter_no) qs.set('chapter_no', String(chapter_no));
    return request<SLO[]>(`/api/questions/slos?${qs}`);
  },

  sloCoverage: (class_level = 9, subject = 'Physics', filters: MeterFilters = {}) =>
    request<SloCoverage>(`/api/questions/slo-coverage?${meterQuery(class_level, subject, filters)}`),

  // ------------------------------------------------ Slice 4: review queue
  // ------------------------------------------------ Package B: SLO tag proposals
  sloSummary: () => request<SloTagSummary>('/api/admin/slo-tagging/summary'),
  sloQueue: (pool: 'tier_a' | 'authored' | 'ambiguous') =>
    request<SloTagRow[]>(`/api/admin/slo-tagging/queue?pool=${pool}`),
  sloDecide: (id: number, body: { decision: 'confirm' | 'override' | 'assign' | 'skip'; level?: string }) =>
    request<SloTagRow>(`/api/admin/slo-tagging/proposals/${id}/decide`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  reviewQueue: (status: 'open' | 'resolved' | 'dismissed' | 'all' = 'open') =>
    request<Flag[]>(`/api/admin/flags?status=${status}`),

  reviewSummary: () =>
    request<{
      open: number;
      resolved: number;
      dismissed: number;
      open_by_reason: Record<string, number>;
      held_out_of_new_papers: number;
    }>('/api/admin/flags/summary'),

  resolveFlag: (
    id: number,
    payload: { resolution: 'fixed' | 'kept' | 'archived'; note?: string; edits?: Partial<QuestionInput> },
  ) =>
    request<Flag>(`/api/admin/flags/${id}/resolve`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // ------------------------------------------------------- question import
  importFields: () =>
    request<{ fields: { key: string; label: string; required: boolean; help: string }[] }>(
      '/api/questions/import/fields',
    ),

  templateUrl: apiUrl('/api/questions/import/template'),

  importPreview: (file: File, mapping?: Record<string, string>) => {
    const form = new FormData();
    form.append('file', file);
    if (mapping) form.append('mapping', JSON.stringify(mapping));
    return requestForm<ImportPreview>('/api/questions/import/preview', form);
  },

  importCommit: (file: File, mapping: Record<string, string>) => {
    const form = new FormData();
    form.append('file', file);
    form.append('mapping', JSON.stringify(mapping));
    form.append('confirm', 'true');
    return requestForm<ImportResult>('/api/questions/import/commit', form);
  },

  // ------------------------------------------- public licence record (no auth)
  licenses: async (): Promise<LicensesResponse> => {
    const res = await fetch(apiUrl('/api/licenses'));
    if (!res.ok) throw new Error(`Could not load the licence record (${res.status})`);
    return (await res.json()) as LicensesResponse;
  },

  license: async (key: string): Promise<LicenseSource> => {
    const res = await fetch(apiUrl(`/api/licenses/${encodeURIComponent(key)}`));
    if (!res.ok) throw new Error(`No licence record for '${key}'`);
    return (await res.json()) as LicenseSource;
  },

  // ------------------------------------------------- public invite flow
  invitationPreview: (token: string) => request<InvitationPreview>(`/api/invitations/${encodeURIComponent(token)}`),

  acceptInvitation: (payload: { token: string; full_name: string; password: string }) =>
    request<{ ok: boolean; email: string; role: string; school_name: string }>('/api/invitations/accept', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // ------------------------------------------------------------ Slice 7
  /** One page of the bank with the total for the whole filtered set (D-13). */
  questionPage: (
    params: {
      class_level?: number;
      subject?: string;
      chapter_no?: number;
      item_type?: string;
      bloom_level?: number;
      slo_code?: string;
      ownership?: 'all' | 'mine' | 'shared';
      include_archived?: boolean;
      /** MEGA-TURN #5 (Phase D). Lists are sent as repeated params: marks=1&marks=5. */
      marks?: number[];
      item_types?: string[];
      source_types?: string[];
      board?: string;
      year?: number;
      topic?: string;
      include_past?: boolean;
      include_model?: boolean;
      limit?: number;
      offset?: number;
    } = {},
  ) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v === undefined || v === null || v === '') return;
      if (Array.isArray(v)) v.forEach((x) => q.append(k, String(x)));
      else q.set(k, String(v));
    });
    return request<QuestionPage>(`/api/questions/page?${q.toString()}`);
  },

  paperEdit: (id: number, payload: PaperEditInput) =>
    request<Paper>(`/api/papers/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  revisions: (paperId: number) => request<RevisionSummary[]>(`/api/papers/${paperId}/revisions`),

  revision: (paperId: number, no: number) =>
    request<RevisionDetail>(`/api/papers/${paperId}/revisions/${no}`),

  revisionDiff: (paperId: number, fromRev: number, toRev?: number) => {
    const q = new URLSearchParams({ from_rev: String(fromRev) });
    if (toRev !== undefined) q.set('to_rev', String(toRev));
    return request<RevisionDiff>(`/api/papers/${paperId}/revisions/diff?${q.toString()}`);
  },

  revisionRestore: (paperId: number, no: number) =>
    request<RestoreResult>(`/api/papers/${paperId}/revisions/${no}/restore`, { method: 'POST' }),

  analytics: () => request<AnalyticsPayload>('/api/admin/analytics'),

  duplicates: () => request<DuplicateQueue>('/api/admin/duplicates'),

  duplicateDecide: (payload: {
    low_id: number;
    high_id: number;
    decision: 'keep_both' | 'archive_low' | 'archive_high';
    note?: string;
  }) =>
    request<{ decision: string; at: string | null; archived: boolean }>('/api/admin/duplicates/decide', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  superSources: () => request<{ sources: SuperSource[] }>('/api/super/sources'),

  superPurge: (
    sourceId: string,
    payload: { reason: string; requester: string; dry_run: boolean; confirm_manifest_hash?: string },
  ) =>
    request<PurgeResult>(`/api/super/sources/${encodeURIComponent(sourceId)}/purge`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  superReinstate: (sourceId: string, payload: { reason: string; purge_id?: number }) =>
    request<PurgeResult>(`/api/super/sources/${encodeURIComponent(sourceId)}/reinstate`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  superPurges: (sourceId?: string) =>
    request<SourcePurgeRow[]>(
      `/api/super/purges${sourceId ? `?source_id=${encodeURIComponent(sourceId)}` : ''}`,
    ),
};
