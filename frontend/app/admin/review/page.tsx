'use client';

/**
 * /admin/review — the flag review queue (SchoolAdmin).
 *
 * A teacher reported something; this page is where it stops being a note and becomes a
 * decision. Three honest options, and the page says what each one does:
 *
 *   Fix and approve  — correct the item (inline, no tab-hopping) and close the flag.
 *   Keep as is       — the item is right; the flag is dismissed and it returns to the
 *                      generator's pool.
 *   Archive          — the item should not be used; it leaves the bank. Only the
 *                      school's own rows can be archived: the shared bank belongs to
 *                      every school, so the page offers "duplicate and fix" instead.
 *
 * Near-duplicates (risk register D-02) are shown alongside each flag, because "this is
 * wrong" and "we already have this one" need different answers.
 */
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import Nav from '@/components/nav';
import ProvenanceBadge from '@/components/badge';
import DuplicateReview from '@/components/duplicate-review';
import SloTaggingPanel from '@/components/slo-tagging-panel';
import DraftReviewQueue from '@/components/draft-review-queue';
import { useRequireRole } from '@/lib/session';
import { clean, isUrdu } from '@/lib/text';
import type { Flag, QuestionInput } from '@/lib/types';

const REASON_LABEL: Record<string, string> = {
  wrong_answer: 'Wrong answer or key',
  typo: 'Typo or printing mistake',
  off_syllabus: 'Off the syllabus',
  duplicate: 'Duplicate',
  unclear: 'Unclear wording',
  inappropriate: 'Inappropriate content',
  out_of_date: 'Out of date',
  other: 'Other',
};

type Decision = 'fixed' | 'kept' | 'archived';

export default function ReviewPage() {
  const user = useRequireRole('school_admin');
  const [flags, setFlags] = useState<Flag[]>([]);
  const [status, setStatus] = useState<'open' | 'resolved' | 'dismissed' | 'all'>('open');
  const [summary, setSummary] = useState<{ open: number; held_out_of_new_papers: number } | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // per-flag draft: the correction the reviewer may apply while resolving
  const [drafts, setDrafts] = useState<Record<number, { stem: string; answer: string; note: string }>>({});
  const [expanded, setExpanded] = useState<number | null>(null);

  const load = useCallback(() => {
    api.reviewQueue(status).then(setFlags).catch((e) => setError(e.message));
    api
      .reviewSummary()
      .then((s) => setSummary({ open: s.open, held_out_of_new_papers: s.held_out_of_new_papers }))
      .catch(() => undefined);
  }, [status]);

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  async function resolve(flag: Flag, decision: Decision) {
    setBusy(flag.id);
    setError(null);
    try {
      const draft = drafts[flag.id];
      const edits: Partial<QuestionInput> = {};
      if (decision === 'fixed' && draft) {
        if (draft.stem.trim() && draft.stem !== (flag.question?.stem_en ?? '')) {
          edits.stem_en = draft.stem.trim();
        }
        if (draft.answer.trim() && draft.answer !== (flag.question?.answer_en ?? '')) {
          edits.answer_en = draft.answer.trim();
        }
      }
      await api.resolveFlag(flag.id, {
        resolution: decision,
        note: draft?.note?.trim() || undefined,
        ...(Object.keys(edits).length ? { edits } : {}),
      });
      setNotice(
        decision === 'kept'
          ? `${flag.question_code} was kept. It returns to the pool for new papers.`
          : decision === 'archived'
            ? `${flag.question_code} was archived and will not be drawn again.`
            : `${flag.question_code} was corrected and the flag closed.`,
      );
      load();
      window.setTimeout(() => setNotice(null), 6000);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not resolve the flag');
    } finally {
      setBusy(null);
    }
  }

  if (!user) return null;

  return (
    <main className="mx-auto max-w-5xl px-4 py-8">
      <Nav
        title="Review queue"
        subtitle={
          summary
            ? `${summary.open} open · ${summary.held_out_of_new_papers} held out of new papers`
            : undefined
        }
      />

      {error && <p className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
      {notice && (
        <p className="mb-4 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-900">
          {notice}
        </p>
      )}

      <DraftReviewQueue />

      <h2 className="mb-2 text-lg font-semibold">Flags</h2>
      <div className="mb-4 flex gap-2">
        {(['open', 'resolved', 'dismissed', 'all'] as const).map((s) => (
          <button
            key={s}
            className={status === s ? 'btn-primary' : 'btn-ghost'}
            onClick={() => setStatus(s)}
          >
            {s}
          </button>
        ))}
      </div>

      {flags.length === 0 ? (
        <p className="card p-6 text-sm text-gray-600">
          Nothing here. When a teacher reports a problem with a question it appears in this
          queue, and the question is held out of new papers until you decide.
        </p>
      ) : (
        <ul className="space-y-4">
          {flags.map((flag) => {
            const q = flag.question;
            const isOpen = flag.status === 'open';
            const draft = drafts[flag.id] ?? {
              stem: q?.stem_en ?? '',
              answer: q?.answer_en ?? '',
              note: '',
            };
            return (
              <li key={flag.id} className="card p-4">
                <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
                  <span className="badge bg-red-100 text-red-800">{REASON_LABEL[flag.reason] ?? flag.reason}</span>
                  <span className="font-mono text-gray-500">{flag.question_code}</span>
                  <span className="text-gray-500">
                    reported by {flag.reported_by ?? '—'} on{' '}
                    {new Date(flag.created_at).toLocaleString()}
                  </span>
                  {!isOpen && (
                    <span className="badge bg-gray-100 text-gray-700">
                      {flag.status} · {flag.resolution}
                    </span>
                  )}
                </div>

                {flag.comment && (
                  <p className="mb-2 rounded border border-amber-200 bg-amber-50 p-2 text-sm text-amber-900">
                    “{flag.comment}”
                  </p>
                )}

                {q && (
                  <>
                    <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
                      <span className="badge bg-indigo-100 text-indigo-800">
                        {q.item_type.toUpperCase()}
                      </span>
                      <ProvenanceBadge badge={q.badge} small />
                      <span className="badge bg-gray-100 text-gray-700">
                        Ch {q.chapter_no} · Bloom {q.bloom_level}
                      </span>
                      {q.slo_codes.map((c) => (
                        <span key={c} className="badge bg-cyan-50 text-cyan-800">
                          {c}
                        </span>
                      ))}
                      {!q.editable && (
                        <span className="badge bg-violet-50 text-violet-800">shared bank</span>
                      )}
                    </div>

                    {q.stem_ur && <p className="urdu mb-1">{clean(q.stem_ur)}</p>}
                    {q.stem_en && <p className="mb-1 text-sm text-gray-900">{clean(q.stem_en)}</p>}
                    {q.options.length > 0 && (
                      <ul
                        className="mb-1 grid gap-1 sm:grid-cols-2"
                        dir={isUrdu(q.stem_ur) ? 'rtl' : 'ltr'}
                      >
                        {q.options.map((o) => (
                          <li
                            key={o.label}
                            className={`rounded px-2 py-0.5 text-sm ${
                              o.is_correct
                                ? 'bg-emerald-50 font-medium text-emerald-900'
                                : 'text-gray-700'
                            }`}
                          >
                            ({o.label}){' '}
                            {isUrdu(o.text) ? (
                              <span className="urdu inline-block">{clean(o.text)}</span>
                            ) : (
                              clean(o.text)
                            )}
                          </li>
                        ))}
                      </ul>
                    )}
                    {q.answer_en && (
                      <p className="text-xs text-gray-600">
                        <span className="font-semibold">Answer on file:</span> {clean(q.answer_en)}
                      </p>
                    )}

                    {q.similar.length > 0 && (
                      <div className="mt-2 rounded border border-gray-200 bg-gray-50 p-2">
                        <p className="text-[11px] font-semibold uppercase tracking-wide text-gray-500">
                          Possibly the same question
                        </p>
                        <ul className="mt-1 space-y-1">
                          {q.similar.map((s) => (
                            <li key={s.id} className="text-xs text-gray-700">
                              <span className="font-mono">{s.code}</span> ·{' '}
                              {Math.round(s.similarity * 100)}% similar · {s.status} —{' '}
                              {clean(s.stem ?? '')?.slice(0, 90)}…
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {isOpen && (
                      <div className="mt-3">
                        <button
                          className="text-xs text-sky-700 underline"
                          onClick={() => setExpanded(expanded === flag.id ? null : flag.id)}
                        >
                          {expanded === flag.id ? 'hide the fix form' : 'fix it here'}
                        </button>

                        {expanded === flag.id && (
                          <div className="mt-2 space-y-2 rounded border border-gray-200 p-3">
                            <label className="block">
                              <span className="label">Corrected question text (English)</span>
                              <textarea
                                className="input"
                                rows={2}
                                value={draft.stem}
                                onChange={(e) =>
                                  setDrafts({
                                    ...drafts,
                                    [flag.id]: { ...draft, stem: e.target.value },
                                  })
                                }
                              />
                            </label>
                            <label className="block">
                              <span className="label">Corrected answer</span>
                              <input
                                className="input"
                                value={draft.answer}
                                onChange={(e) =>
                                  setDrafts({
                                    ...drafts,
                                    [flag.id]: { ...draft, answer: e.target.value },
                                  })
                                }
                              />
                            </label>
                            <label className="block">
                              <span className="label">Reviewer note</span>
                              <input
                                className="input"
                                value={draft.note}
                                onChange={(e) =>
                                  setDrafts({
                                    ...drafts,
                                    [flag.id]: { ...draft, note: e.target.value },
                                  })
                                }
                              />
                            </label>
                          </div>
                        )}

                        <div className="mt-3 flex flex-wrap gap-2">
                          <button
                            className="btn-primary"
                            disabled={busy === flag.id}
                            onClick={() => void resolve(flag, 'fixed')}
                          >
                            Fix and approve
                          </button>
                          <button
                            className="btn-ghost"
                            disabled={busy === flag.id}
                            onClick={() => void resolve(flag, 'kept')}
                          >
                            Keep as is
                          </button>
                          <button
                            className="btn-ghost"
                            disabled={busy === flag.id || !q?.editable}
                            title={
                              q?.editable
                                ? 'Archive this question'
                                : 'Shared-bank questions cannot be archived by one school'
                            }
                            onClick={() => void resolve(flag, 'archived')}
                          >
                            Archive the question
                          </button>
                        </div>
                      </div>
                    )}
                  </>
                )}

                {!isOpen && flag.resolution_note && (
                  <p className="mt-2 text-xs text-gray-600">
                    <span className="font-semibold">Reviewer:</span> {flag.resolution_note}
                    {flag.resolved_by ? ` — ${flag.resolved_by}` : ''}
                  </p>
                )}
              </li>
            );
          })}
        </ul>
      )}

      <p className="mt-6 text-xs text-gray-500">
        Questions with an open flag are not drawn onto new papers for this school. See the{' '}
        <Link className="underline" href="/question-bank">
          question bank
        </Link>{' '}
        for the flag badges.
      </p>
      <DuplicateReview />

      <SloTaggingPanel />
    </main>
  );
}
