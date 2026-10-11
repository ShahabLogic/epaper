'use client';

/**
 * DuplicateReview — near-duplicate pairs awaiting a ruling (D-02, Slice 7).
 *
 * Each pair is shown side by side with the stems, so a reviewer can tell "this is wrong"
 * from "we already have this one". Three rulings:
 *   * Keep both — the two are different questions. Recorded, and the pair leaves the queue.
 *   * Archive one copy — it leaves the bank. Papers that already use it still print it.
 *     A school can archive only its own copy; a shared board question cannot be archived
 *     by a school, and the page says why instead of hiding the button.
 *
 * Every ruling is recorded (append-only). Nothing is deleted.
 */
import { useCallback, useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { clean, isUrdu } from '@/lib/text';
import type { DuplicateBrief, DuplicateQueue } from '@/lib/types';

function Stem({ q }: { q: DuplicateBrief }) {
  const urdu = isUrdu(q.stem);
  return (
    <div className="min-w-0 flex-1">
      <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-gray-600">
        <span className="font-mono text-gray-900">{q.code}</span>
        <span>Ch. {q.chapter_no}</span>
        <span>{q.item_type}</span>
        <span className={`badge ${q.shared ? 'bg-sky-100 text-sky-800' : 'bg-emerald-100 text-emerald-800'}`}>
          {q.shared ? 'Shared board bank' : 'This school'}
        </span>
        {q.archived && <span className="badge bg-gray-200 text-gray-700">archived</span>}
      </div>
      <p className={`whitespace-pre-line text-sm text-gray-900 ${urdu ? 'urdu' : ''}`} dir={urdu ? 'rtl' : 'ltr'}>
        {clean(q.stem) || <em className="text-gray-500">(no stem text)</em>}
      </p>
    </div>
  );
}

export default function DuplicateReview() {
  const [queue, setQueue] = useState<DuplicateQueue | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showDecided, setShowDecided] = useState(false);

  const load = useCallback(() => {
    api.duplicates().then(setQueue).catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function decide(
    low: DuplicateBrief,
    high: DuplicateBrief,
    decision: 'keep_both' | 'archive_low' | 'archive_high',
  ) {
    const key = `${low.id}-${high.id}`;
    if (decision !== 'keep_both') {
      const target = decision === 'archive_low' ? low : high;
      if (!window.confirm(
        `Archive ${target.code}? It leaves the bank. Papers that already use it still print it, ` +
        'and you can bring it back with “Include archived questions” in the bank.',
      )) return;
    }
    setBusy(key);
    setError(null);
    try {
      await api.duplicateDecide({
        low_id: low.id,
        high_id: high.id,
        decision,
        note: notes[key]?.trim() || undefined,
      });
      setNotice(
        decision === 'keep_both'
          ? `Recorded: ${low.code} and ${high.code} are different questions.`
          : `Archived ${decision === 'archive_low' ? low.code : high.code}. The ruling is recorded.`,
      );
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not record that ruling');
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="card mt-8 p-5 text-sm" data-testid="duplicate-review">
      <h2 className="text-base font-semibold text-gray-900">Near-duplicate questions</h2>
      <p className="mt-1 text-xs text-gray-600">
        Pairs whose wording overlaps heavily (word-set similarity of at least{' '}
        {queue ? queue.threshold : 0.55}). Same class, subject and item type only. Decide which
        is which; nothing is deleted.
      </p>

      {notice && <p className="mt-3 rounded bg-emerald-50 px-3 py-2 text-xs text-emerald-900">{notice}</p>}
      {error && <p className="mt-3 rounded bg-red-50 px-3 py-2 text-xs text-red-800">{error}</p>}

      {!queue && !error && <p className="mt-3 text-xs text-gray-500">Loading…</p>}

      {queue && queue.open.length === 0 && (
        <p className="mt-3 text-xs text-gray-600" data-testid="duplicates-empty">
          No near-duplicate pairs are waiting for a ruling.
        </p>
      )}

      {queue && queue.open_total > queue.open.length && (
        <p className="mt-3 text-xs text-gray-600" data-testid="duplicates-capped">
          Showing the {queue.open.length} most similar of {queue.open_total} open pairs. Each ruling brings the next
          pair up. Pairs share class, subject and item type.
        </p>
      )}

      <ul className="mt-3 space-y-4" data-testid="duplicate-pairs">
        {queue?.open.map((p) => {
          const key = `${p.low.id}-${p.high.id}`;
          const lowBlocked = !p.low.editable;
          const highBlocked = !p.high.editable;
          return (
            <li key={key} className="rounded border border-gray-200 p-3" data-testid="duplicate-pair">
              <div className="mb-2 text-xs text-gray-600">
                Similarity <strong>{p.similarity.toFixed(2)}</strong>
              </div>
              <div className="flex flex-col gap-4 md:flex-row">
                <Stem q={p.low} />
                <Stem q={p.high} />
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <button
                  className="btn-ghost"
                  disabled={busy === key}
                  onClick={() => void decide(p.low, p.high, 'keep_both')}
                  data-testid="keep-both"
                >
                  Keep both — different questions
                </button>
                <button
                  className="btn-ghost"
                  disabled={busy === key || lowBlocked}
                  title={lowBlocked ? 'A school cannot archive a shared board question.' : undefined}
                  onClick={() => void decide(p.low, p.high, 'archive_low')}
                >
                  Archive {p.low.code}
                </button>
                <button
                  className="btn-ghost"
                  disabled={busy === key || highBlocked}
                  title={highBlocked ? 'A school cannot archive a shared board question.' : undefined}
                  onClick={() => void decide(p.low, p.high, 'archive_high')}
                >
                  Archive {p.high.code}
                </button>
                <input
                  className="input min-w-[12rem] flex-1 py-1 text-xs"
                  placeholder="Note (optional)"
                  value={notes[key] ?? ''}
                  onChange={(e) => setNotes({ ...notes, [key]: e.target.value })}
                  aria-label="Note for this ruling"
                />
              </div>
              {(lowBlocked || highBlocked) && (
                <p className="mt-2 text-[11px] text-gray-500">
                  {lowBlocked && highBlocked
                    ? 'Both are shared board questions: a school can only keep both or report them.'
                    : `${lowBlocked ? p.low.code : p.high.code} is a shared board question and cannot be archived by this school.`}
                </p>
              )}
            </li>
          );
        })}
      </ul>

      {queue && queue.decided.length > 0 && (
        <div className="mt-6">
          <button className="text-xs text-sky-700 underline" onClick={() => setShowDecided((v) => !v)}>
            {showDecided ? 'Hide' : 'Show'} decided pairs ({queue.decided_total}{queue.decided_total > queue.decided.length ? `, latest ${queue.decided.length}` : ''})
          </button>
          {showDecided && (
            <ul className="mt-2 divide-y divide-gray-100 text-xs" data-testid="duplicate-decided">
              {queue.decided.map((p) => (
                <li key={`${p.low.id}-${p.high.id}`} className="py-2">
                  <span className="font-mono">{p.low.code}</span> ↔ <span className="font-mono">{p.high.code}</span>
                  {' · '}
                  <strong>
                    {p.decision.decision === 'keep_both'
                      ? 'kept both'
                      : `archived ${p.decision.decision === 'archive_low' ? p.low.code : p.high.code}`}
                  </strong>
                  {p.decision.note && <span className="text-gray-600"> — “{p.decision.note}”</span>}
                  <span className="text-gray-500">
                    {' '}· {p.decision.actor_email ?? 'unknown'} · {p.decision.at ? new Date(p.decision.at).toLocaleDateString('en-PK') : ''}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
