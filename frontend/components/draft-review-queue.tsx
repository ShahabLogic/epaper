'use client';

/**
 * Draft review queue (MEGA-TURN #5, Phase F). Lists this school's unapproved drafts, 25 a page,
 * with bulk approve (a random spot-check sample is held back and stays a draft) and bulk reject
 * (archives, never deletes). Nothing here approves on arrival; every action is a human request
 * and every one is audited on the server.
 */
import { useEffect, useState } from 'react';
import { bank, type ReviewBatch, type ReviewQueue } from '@/lib/bank';
import { clean, isUrdu } from '@/lib/text';

const PAGE_SIZE = 25;

export default function DraftReviewQueue() {
  const [batches, setBatches] = useState<ReviewBatch[]>([]);
  const [batch, setBatch] = useState('');
  const [sourceType, setSourceType] = useState('');
  const [board, setBoard] = useState('');
  const [page, setPage] = useState(1);
  const [queue, setQueue] = useState<ReviewQueue | null>(null);
  const [spotN, setSpotN] = useState(3);
  const [threshold, setThreshold] = useState(20);
  const [seed, setSeed] = useState('');
  const [reason, setReason] = useState('');
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const hasFilter = Boolean(batch || sourceType || board.trim());

  const load = () => {
    bank
      .reviewQueue({ page, page_size: PAGE_SIZE, batch, source_type: sourceType, board: board.trim() })
      .then(setQueue)
      .catch((e) => setError(e.message));
  };

  useEffect(() => {
    bank.reviewBatches().then(setBatches).catch(() => undefined);
  }, []);

  useEffect(load, [page, batch, sourceType, board]); // eslint-disable-line react-hooks/exhaustive-deps

  const approve = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await bank.bulkApprove({
        ...(batch ? { batch } : {}),
        ...(sourceType ? { source_type: sourceType } : {}),
        ...(board.trim() ? { board: board.trim() } : {}),
        spot_check_n: spotN,
        spot_check_threshold: threshold,
        ...(seed.trim() ? { seed: Number(seed) } : {}),
      });
      setMessage(
        `Approved ${r.approved_count}. Held back ${r.held_count} for spot-check` +
          (r.held_codes.length ? `: ${r.held_codes.join(', ')}.` : '.'),
      );
      load();
      bank.reviewBatches().then(setBatches).catch(() => undefined);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Bulk approve failed.');
    } finally {
      setBusy(false);
    }
  };

  const reject = async () => {
    if (!window.confirm('Archive every draft matching these filters? Rows are kept, not deleted.')) return;
    setBusy(true);
    setError(null);
    try {
      const r = await bank.bulkReject({
        ...(batch ? { batch } : {}),
        ...(sourceType ? { source_type: sourceType } : {}),
        ...(board.trim() ? { board: board.trim() } : {}),
        reason: reason.trim(),
      });
      setMessage(`Archived ${r.rejected_count} draft(s). Reason recorded in the audit log.`);
      setReason('');
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Bulk reject failed.');
    } finally {
      setBusy(false);
    }
  };

  const pages = queue ? queue.pages : 1;

  return (
    <section className="card mb-6 p-4" aria-labelledby="drafts-h">
      <h2 id="drafts-h" className="mb-1 text-lg font-semibold">Drafts awaiting review</h2>
      <p className="mb-3 text-sm text-gray-600">
        Nothing is approved automatically. Bulk approve holds back a random spot-check sample, which stays a draft.
      </p>
      {error && <p className="mb-2 text-sm text-red-700">{error}</p>}
      {message && <p className="mb-2 rounded bg-emerald-50 px-2 py-1 text-sm text-emerald-900">{message}</p>}

      <div className="mb-3 grid gap-3 sm:grid-cols-4">
        <div>
          <label className="label" htmlFor="rv-batch">Batch</label>
          <select id="rv-batch" className="input" value={batch} onChange={(e) => { setBatch(e.target.value); setPage(1); }}>
            <option value="">All batches</option>
            {batches.map((b) => (
              <option key={`${b.batch}-${b.source_type}`} value={b.batch ?? ''}>
                {b.batch} · {b.source_type} · {b.count}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="label" htmlFor="rv-src">Source type</label>
          <select id="rv-src" className="input" value={sourceType} onChange={(e) => { setSourceType(e.target.value); setPage(1); }}>
            <option value="">Any</option>
            <option value="dataset">Dataset</option>
            <option value="past_paper">Past paper</option>
            <option value="model_paper">Model paper</option>
            <option value="ai_generated">AI-generated</option>
            <option value="ai">AI (pipeline)</option>
          </select>
        </div>
        <div>
          <label className="label" htmlFor="rv-board">Board</label>
          <input id="rv-board" className="input" value={board} onChange={(e) => { setBoard(e.target.value); setPage(1); }} />
        </div>
        <div className="flex items-end text-sm text-gray-600">
          {queue ? `${queue.total.toLocaleString()} draft(s)` : 'Loading…'}
        </div>
      </div>

      {queue && queue.items.length === 0 ? (
        <p className="mb-3 text-sm text-gray-500">No drafts match these filters.</p>
      ) : (
        <table className="mb-3 w-full text-sm">
          <thead className="text-left text-xs uppercase text-gray-500">
            <tr>
              <th className="py-1">Code</th>
              <th>Subject</th>
              <th>Source</th>
              <th>Board / year</th>
              <th>Question</th>
            </tr>
          </thead>
          <tbody>
            {queue?.items.map((it) => (
              <tr key={it.id} className="border-t align-top">
                <td className="py-1 font-mono text-xs">{it.code}</td>
                <td>{it.subject} · {it.class_level}</td>
                <td>{it.source_type}</td>
                <td>{[it.board, it.year].filter(Boolean).join(' · ') || '—'}</td>
                <td dir={isUrdu(it.stem) ? 'rtl' : 'ltr'} className="max-w-md truncate">{clean(it.stem)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <nav className="mb-4 flex items-center gap-3 text-sm">
        <button className="btn-ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
        <span>Page {page} of {pages}</span>
        <button className="btn-ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
      </nav>

      <div className="grid gap-4 border-t pt-4 sm:grid-cols-2">
        <div className="space-y-2">
          <h3 className="text-sm font-semibold">Bulk approve the matching drafts</h3>
          <div className="flex flex-wrap gap-3 text-sm">
            <label className="flex items-center gap-1">Spot-check sample
              <input className="input w-20" type="number" min={0} value={spotN} onChange={(e) => setSpotN(Number(e.target.value))} />
            </label>
            <label className="flex items-center gap-1">Required for batches of
              <input className="input w-20" type="number" min={1} value={threshold} onChange={(e) => setThreshold(Number(e.target.value))} />
            </label>
            <label className="flex items-center gap-1">Seed (optional)
              <input className="input w-24" inputMode="numeric" value={seed} onChange={(e) => setSeed(e.target.value)} />
            </label>
          </div>
          <p className="text-xs text-gray-500">Batches at or above the threshold must keep a spot-check sample.</p>
          <button className="btn-primary" disabled={!hasFilter || busy} onClick={approve}>Approve matching drafts</button>
        </div>
        <div className="space-y-2">
          <h3 className="text-sm font-semibold">Bulk reject (archive) the matching drafts</h3>
          <input className="input" placeholder="Reason (required, 5+ characters)" value={reason} onChange={(e) => setReason(e.target.value)} />
          <button className="btn-ghost" disabled={!hasFilter || reason.trim().length < 5 || busy} onClick={reject}>
            Archive matching drafts
          </button>
          {!hasFilter && <p className="text-xs text-gray-500">Choose a batch, source type or board first.</p>}
        </div>
      </div>
    </section>
  );
}
