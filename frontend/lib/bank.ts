/**
 * MEGA-TURN #5 client for the new surfaces: PDF library (Phase C), saved searches (Phase D),
 * the draft review queue (Phase F) and OMR sheets (Phase E). Same relative-URL rule as api.ts.
 */
import { request, downloadAuthed } from '@/lib/api';

export type LibraryHit = {
  pdf_file_id: number;
  page_no: number;
  snippet: string;
  board: string;
  class_level: number | null;
  subject: string | null;
  year: number | null;
  session: string | null;
  doc_type: 'past_paper' | 'model_paper';
  source_url: string | null;
  pdf_url: string;
};
export type LibrarySearch = { total: number; results: LibraryHit[]; query: string };
export type LibraryStats = {
  documents: number;
  excluded_documents: number;
  [k: string]: unknown;
};

export type SavedSearch = {
  id: number;
  name: string;
  scope: 'personal' | 'school';
  filters: Record<string, unknown>;
  owner_user_id: number;
  created_at: string | null;
  archived_at: string | null;
};
export type SavedSearchRun = { search: SavedSearch; total: number; offset: number; limit: number; codes: string[] };

export type ReviewItem = {
  id: number;
  code: string;
  subject: string;
  class_level: number;
  source_type: string | null;
  board: string | null;
  year: number | null;
  batch: string | null;
  stem: string;
};
export type ReviewQueue = { page: number; page_size: number; total: number; pages: number; items: ReviewItem[] };
export type ReviewBatch = { batch: string | null; source_type: string | null; count: number };
export type BulkApproveResult = {
  approved_count: number;
  held_count: number;
  held_ids: number[];
  held_codes: string[];
};

const qs = (params: Record<string, unknown>) => {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v === undefined || v === null || v === '') return;
    if (Array.isArray(v)) v.forEach((x) => q.append(k, String(x)));
    else q.set(k, String(v));
  });
  return q.toString();
};

export const bank = {
  libraryStats: () => request<LibraryStats>('/api/library/stats'),
  librarySearch: (params: {
    q: string;
    class_level?: number;
    subject?: string;
    board?: string;
    year?: number;
    doc_type?: string;
    limit?: number;
    offset?: number;
  }) => request<LibrarySearch>(`/api/library/search?${qs(params)}`),
  openLibraryPdf: (fileId: number, filename: string) =>
    downloadAuthed(`/api/library/files/${fileId}/pdf`, filename, { openInTab: true }),

  savedSearches: (includeArchived = false) =>
    request<SavedSearch[]>(`/api/saved-searches?${qs({ include_archived: includeArchived })}`),
  createSavedSearch: (body: { name: string; scope: 'personal' | 'school'; filters: Record<string, unknown> }) =>
    request<SavedSearch>('/api/saved-searches', { method: 'POST', body: JSON.stringify(body) }),
  runSavedSearch: (id: number, offset = 0) =>
    request<SavedSearchRun>(`/api/saved-searches/${id}/run?${qs({ offset })}`),
  archiveSavedSearch: (id: number) => request<SavedSearch>(`/api/saved-searches/${id}/archive`, { method: 'POST' }),

  reviewQueue: (params: { page?: number; page_size?: number; source_type?: string; board?: string; batch?: string }) =>
    request<ReviewQueue>(`/api/review/queue?${qs(params)}`),
  reviewBatches: () => request<ReviewBatch[]>('/api/review/batches'),
  bulkApprove: (body: {
    source_type?: string;
    board?: string;
    batch?: string;
    spot_check_n: number;
    spot_check_threshold: number;
    seed?: number;
  }) => request<BulkApproveResult>('/api/review/bulk/approve', { method: 'POST', body: JSON.stringify(body) }),
  bulkReject: (body: { source_type?: string; board?: string; batch?: string; reason: string }) =>
    request<{ rejected_count: number }>('/api/review/bulk/reject', { method: 'POST', body: JSON.stringify(body) }),

  openOmrSheet: (path: string, filename: string) => downloadAuthed(path, filename, { openInTab: true }),
};

/** Splits a server snippet into plain and highlighted segments. The server does not escape
 *  snippet text, so the page renders these as text nodes and never as HTML. */
export function snippetParts(snippet: string): { text: string; mark: boolean }[] {
  const out: { text: string; mark: boolean }[] = [];
  const re = /<mark>([\s\S]*?)<\/mark>/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(snippet)) !== null) {
    if (m.index > last) out.push({ text: snippet.slice(last, m.index), mark: false });
    out.push({ text: m[1], mark: true });
    last = m.index + m[0].length;
  }
  if (last < snippet.length) out.push({ text: snippet.slice(last), mark: false });
  return out;
}
