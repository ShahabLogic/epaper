'use client';

/**
 * /super/sources — the takedown screen (D-12). SuperAdmin only.
 *
 * The rules this page is built around are the server's, and the screen only makes them
 * visible:
 *   * ONE source per request. A takedown names one rights-holder's source.
 *   * A dry run is the default and changes nothing. It shows the exact question set, and a
 *     manifest hash.
 *   * A purge is accepted only with that hash. If the set has moved since the dry run, the
 *     server refuses (409) and the page asks for a fresh dry run.
 *   * A purge withdraws questions; it never deletes them, and papers keep existing with a
 *     "content removed" notice where a question was. Every action lands in the purge log.
 */
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import Nav from '@/components/nav';
import { api, ApiError } from '@/lib/api';
import { useRequireRole } from '@/lib/session';
import type { PurgeResult, SuperSource } from '@/lib/types';

type Panel = { sourceId: string; dry: PurgeResult | null; purged: PurgeResult | null; reinstated: PurgeResult | null };

export default function SourcesPage() {
  const user = useRequireRole('super_admin');
  const [sources, setSources] = useState<SuperSource[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<Panel | null>(null);
  const [reason, setReason] = useState('');
  const [requester, setRequester] = useState('');
  const [reinstateReason, setReinstateReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(() => {
    api.superSources().then((r) => setSources(r.sources)).catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  function openSource(s: SuperSource) {
    setOpen({ sourceId: s.source_id, dry: null, purged: null, reinstated: null });
    setMessage(null);
    setError(null);
    setReason('');
    setRequester('');
    setReinstateReason('');
  }

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof ApiError || e instanceof Error ? e.message : 'The request failed');
    } finally {
      setBusy(false);
    }
  }

  const current = open ? sources.find((s) => s.source_id === open.sourceId) : undefined;
  const reasonOk = reason.trim().length > 0 && requester.trim().length > 0;

  if (!user) return null;

  return (
    <main className="mx-auto max-w-6xl px-4 py-8">
      <Nav title="Takedowns" subtitle="Platform · sources we hold" />
      {error && <p className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
      {message && <p className="mb-4 rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-900">{message}</p>}

      <p className="mb-4 text-sm text-gray-600">
        A takedown acts on <strong>one source at a time</strong>. Start with a dry run: it changes nothing and
        shows the exact questions it would withdraw. The purge is accepted only with the dry run’s manifest hash.
        Every step is written to the <Link className="underline" href="/super/purges">purge log</Link>.
      </p>

      <div className="card overflow-x-auto p-0">
        <table className="w-full text-sm" data-testid="source-table">
          <thead className="bg-gray-50 text-left text-xs uppercase tracking-wide text-gray-500">
            <tr>
              <th className="px-3 py-2">Source</th>
              <th className="px-3 py-2">Tier</th>
              <th className="px-3 py-2 text-right">Live</th>
              <th className="px-3 py-2 text-right">Quarantined</th>
              <th className="px-3 py-2 text-right">Withdrawn</th>
              <th className="px-3 py-2">Last action</th>
              <th className="px-3 py-2"></th>
            </tr>
          </thead>
          <tbody>
            {sources.map((s) => (
              <tr key={s.source_id} className="border-t border-gray-100 align-top" data-testid="source-row">
                <td className="px-3 py-2">
                  <div className="font-medium text-gray-900">{s.name}</div>
                  <div className="font-mono text-[11px] text-gray-500">{s.source_id}</div>
                  <div className="text-[11px] text-gray-500">
                    {s.match_basis === 'registry' ? 'registry source' : 'found only in the database'}
                  </div>
                </td>
                <td className="px-3 py-2">{s.tier ?? '—'}</td>
                <td className="px-3 py-2 text-right">{s.live_count}</td>
                <td className="px-3 py-2 text-right">{s.quarantined_count}</td>
                <td className="px-3 py-2 text-right">{s.purged_count}</td>
                <td className="px-3 py-2 text-xs text-gray-600">
                  {s.last_action ? `${s.last_action} · ${new Date(s.last_action_at ?? '').toLocaleString('en-PK')}` : '—'}
                </td>
                <td className="px-3 py-2 text-right">
                  <button className="btn-ghost" onClick={() => openSource(s)} data-testid="open-takedown">
                    {open?.sourceId === s.source_id ? 'Open' : 'Takedown…'}
                  </button>
                </td>
              </tr>
            ))}
            {sources.length === 0 && (
              <tr>
                <td colSpan={7} className="px-3 py-4 text-gray-500">No sources to show.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {open && current && (
        <section className="card mt-5 p-5 text-sm" data-testid="takedown-panel">
          <h2 className="text-base font-semibold text-gray-900">Takedown: {current.name}</h2>
          <p className="mt-1 text-xs text-gray-600">
            {current.live_count} live question{current.live_count === 1 ? '' : 's'} from this source. The request
            is recorded with your reason and the requester’s name.
          </p>

          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <label>
              <span className="label">Requester (the rights-holder)</span>
              <input className="input" value={requester} onChange={(e) => setRequester(e.target.value)} maxLength={200} />
            </label>
            <label>
              <span className="label">Reason</span>
              <input className="input" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} />
            </label>
          </div>

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              className="btn-ghost"
              disabled={busy || !reasonOk || current.live_count === 0}
              data-testid="dry-run"
              onClick={() =>
                void run(async () => {
                  const dry = await api.superPurge(current.source_id, {
                    reason: reason.trim(), requester: requester.trim(), dry_run: true,
                  });
                  setOpen({ ...open, dry, purged: null });
                  setMessage('Dry run recorded. Nothing has been removed.');
                })
              }
            >
              1 · Dry run (changes nothing)
            </button>
            {open.dry && (
              <button
                className="btn-primary"
                disabled={busy || open.dry.affected_count === 0}
                data-testid="confirm-purge"
                onClick={() => {
                  if (!open.dry) return;
                  if (!window.confirm(
                    `Withdraw ${open.dry.affected_count} question(s) from ${current.name}? ` +
                    'They are hidden from the bank and from new papers. Nothing is deleted, and this can be reversed.',
                  )) return;
                  void run(async () => {
                    const purged = await api.superPurge(current.source_id, {
                      reason: reason.trim(),
                      requester: requester.trim(),
                      dry_run: false,
                      confirm_manifest_hash: open.dry!.manifest_hash,
                    });
                    setOpen({ ...open, purged });
                    setMessage(`Withdrawn: ${purged.affected_count} question(s). Purge #${purged.purge_id}.`);
                    load();
                  });
                }}
              >
                2 · Confirm purge
              </button>
            )}
            {current.purged_count > 0 && (
              <span className="flex flex-wrap items-center gap-2">
                <input
                  className="input w-64 py-1 text-xs"
                  placeholder="Reason to reinstate"
                  value={reinstateReason}
                  onChange={(e) => setReinstateReason(e.target.value)}
                  aria-label="Reason to reinstate"
                />
                <button
                  className="btn-ghost"
                  disabled={busy || !reinstateReason.trim()}
                  data-testid="reinstate"
                  onClick={() =>
                    void run(async () => {
                      const reinstated = await api.superReinstate(current.source_id, {
                        reason: reinstateReason.trim(),
                      });
                      setOpen({ ...open, reinstated });
                      setMessage(`Reinstated ${reinstated.affected_count} question(s). Purge #${reinstated.purge_id}.`);
                      load();
                    })
                  }
                >
                  Reinstate withdrawn questions
                </button>
              </span>
            )}
          </div>

          {open.dry && !open.purged && (
            <div className="mt-4 rounded border border-sky-200 bg-sky-50 p-3 text-xs text-sky-950" data-testid="dry-run-result">
              <p className="font-semibold">Dry run #{open.dry.purge_id} — nothing removed</p>
              <p className="mt-1">
                Would withdraw <strong>{open.dry.affected_count}</strong> question(s):{' '}
                {Object.entries(open.dry.by_status).map(([k, v]) => `${v} ${k}`).join(', ') || 'none'}.
                {open.dry.already_purged > 0 && ` ${open.dry.already_purged} already withdrawn.`}
              </p>
              <p className="mt-1">
                Papers that use them: <strong>{open.dry.papers_referencing}</strong>
                {open.dry.papers_exported !== undefined && ` (${open.dry.papers_exported} already downloaded)`}.
                Those papers stay, with a “content removed” notice where a question was.
              </p>
              <p className="mt-2 font-mono text-[11px] break-all">manifest {open.dry.manifest_hash}</p>
              <p className="mt-1 text-[11px]">Question ids: {open.dry.question_ids.slice(0, 20).join(', ')}{open.dry.question_ids.length > 20 ? ' …' : ''}</p>
            </div>
          )}

          {open.purged && (
            <div className="mt-4 rounded border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950" data-testid="purge-result">
              <p className="font-semibold">Purge #{open.purged.purge_id} recorded</p>
              <p className="mt-1">
                {open.purged.affected_count} question(s) withdrawn; {open.purged.slots_marked_source_removed ?? 0} paper
                slot(s) marked. Reversible with a reinstate.
              </p>
            </div>
          )}
        </section>
      )}
    </main>
  );
}
