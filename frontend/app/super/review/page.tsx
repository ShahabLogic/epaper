'use client';

/**
 * /super/review — the PLATFORM review queue for GLOBAL drafts (R-53, owner 2026-10-10).
 *
 * Global drafts (school_id NULL) are the shared bank: UrduMMLU rows, and any other draft that
 * belongs to no school. Only a SuperAdmin reviews them. A school never sees them here, and this
 * page never shows a school's own draft.
 *
 * Actions: approve (confirm), reject (archive, with a reason), skip (no change, recorded),
 * and set class. An unassigned draft (class not 9-12) cannot be approved until a class is set.
 * Every action is audited on the server with scope "platform".
 */
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { api, ApiError } from '@/lib/api';
import { useRequireRole } from '@/lib/session';
import type { PlatformReviewItem, PlatformReviewPage, PlatformReviewSummary } from '@/lib/types';

const CLASSES = [9, 10, 11, 12];

export default function PlatformReviewPageView() {
  const user = useRequireRole('super_admin');
  const [summary, setSummary] = useState<PlatformReviewSummary | null>(null);
  const [data, setData] = useState<PlatformReviewPage | null>(null);
  const [page, setPage] = useState(1);
  const [sourceDataset, setSourceDataset] = useState('');
  const [classFilter, setClassFilter] = useState<'' | 'unassigned' | number>('');
  const [classChoice, setClassChoice] = useState<Record<number, number>>({});
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [spotN, setSpotN] = useState(0);
  const [threshold, setThreshold] = useState(20);
  const [auditMonth, setAuditMonth] = useState(new Date().toISOString().slice(0, 7));

  const refresh = useCallback(async () => {
    try {
      const [s, d] = await Promise.all([
        api.superReviewSummary(),
        api.superReviewQueue({
          page,
          source_dataset: sourceDataset || undefined,
          class_level: typeof classFilter === 'number' ? classFilter : undefined,
          unassigned: classFilter === 'unassigned',
        }),
      ]);
      setSummary(s);
      setData(d);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load the platform queue');
    }
  }, [page, sourceDataset, classFilter]);

  useEffect(() => {
    if (user) refresh();
  }, [user, refresh]);

  async function run(label: string, fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fn();
      setNotice(label);
      await refresh();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'The action failed');
    } finally {
      setBusy(false);
    }
  }

  function approve(item: PlatformReviewItem) {
    const cls = item.unassigned ? classChoice[item.id] : undefined;
    if (item.unassigned && !cls) {
      setError('Choose a class for this draft first.');
      return;
    }
    run(`Approved ${item.code}.`, () => api.superReviewApprove(item.id, cls ? { class_level: cls } : {}));
  }

  function reject(item: PlatformReviewItem) {
    const reason = window.prompt(`Reason for archiving ${item.code} (at least 5 characters):`);
    if (!reason || reason.trim().length < 5) return;
    run(`Archived ${item.code} (kept, not deleted).`, () => api.superReviewReject(item.id, reason.trim()));
  }

  function skip(item: PlatformReviewItem) {
    run(`Skipped ${item.code}. Nothing changed; the skip is recorded.`, () => api.superReviewSkip(item.id));
  }

  function setClass(item: PlatformReviewItem) {
    const cls = classChoice[item.id];
    if (!cls) return;
    run(`Class set to ${cls} for ${item.code}.`, () => api.superReviewSetClass(item.id, cls));
  }

  function bulkApprove() {
    if (!sourceDataset) {
      setError('Choose a source first. A bulk approve needs a filter.');
      return;
    }
    run('Bulk approve done.', async () => {
      const out = await api.superReviewBulkApprove({
        source_dataset: sourceDataset,
        spot_check_n: spotN,
        spot_check_threshold: threshold,
      });
      setNotice(
        `Approved ${out.approved_count}. Held back as spot-check sample: ${out.held_count} (${out.held_codes.join(', ') || 'none'}). Unassigned, not approved: ${out.unassigned_not_approved}.`,
      );
    });
  }

  if (!user) return null;

  return (
    <main className="mx-auto max-w-6xl px-4 py-8">
      <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Platform review queue</h1>
          <p className="text-sm text-gray-600">
            Shared (global) drafts only. School drafts stay in each school&apos;s own queue.
          </p>
        </div>
        <Link href="/super" className="btn-ghost">
          ← Platform administration
        </Link>
      </header>

      {summary && (
        <section className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="card p-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">Pending</p>
            <p className="mt-1 text-2xl font-bold text-brand-700">{summary.pending}</p>
          </div>
          <div className="card p-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">Class unknown</p>
            <p className="mt-1 text-2xl font-bold text-amber-700">{summary.unassigned}</p>
          </div>
          {Object.entries(summary.by_source_dataset).map(([ds, n]) => (
            <div key={ds} className="card p-4">
              <p className="truncate text-xs font-semibold uppercase tracking-wide text-gray-500">{ds}</p>
              <p className="mt-1 text-2xl font-bold text-gray-800">{n}</p>
            </div>
          ))}
        </section>
      )}

      {error && <p className="mb-3 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
      {notice && <p className="mb-3 rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{notice}</p>}

      <section className="mb-4 flex flex-wrap items-end gap-3">
        <label className="text-sm">
          <span className="block text-xs font-semibold text-gray-600">Source</span>
          <select
            className="input"
            value={sourceDataset}
            onChange={(e) => {
              setSourceDataset(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All sources</option>
            {summary &&
              Object.keys(summary.by_source_dataset).map((ds) => (
                <option key={ds} value={ds}>
                  {ds}
                </option>
              ))}
          </select>
        </label>
        <label className="text-sm">
          <span className="block text-xs font-semibold text-gray-600">Class</span>
          <select
            className="input"
            value={String(classFilter)}
            onChange={(e) => {
              const v = e.target.value;
              setClassFilter(v === '' ? '' : v === 'unassigned' ? 'unassigned' : Number(v));
              setPage(1);
            }}
          >
            <option value="">Any</option>
            {CLASSES.map((c) => (
              <option key={c} value={c}>
                Class {c}
              </option>
            ))}
            <option value="unassigned">Class unknown</option>
          </select>
        </label>
        <div className="ml-auto flex flex-wrap items-end gap-2 text-sm">
          <label>
            <span className="block text-xs font-semibold text-gray-600">Spot-check sample</span>
            <input
              className="input w-24"
              type="number"
              min={0}
              value={spotN}
              onChange={(e) => setSpotN(Number(e.target.value))}
            />
          </label>
          <label>
            <span className="block text-xs font-semibold text-gray-600">Threshold</span>
            <input
              className="input w-24"
              type="number"
              min={1}
              value={threshold}
              onChange={(e) => setThreshold(Number(e.target.value))}
            />
          </label>
          <button className="btn-primary" disabled={busy || !sourceDataset} onClick={bulkApprove}>
            Bulk approve this source
          </button>
        </div>
      </section>

      {data && data.items.length === 0 && (
        <p className="rounded-md bg-slate-50 px-3 py-6 text-center text-sm text-slate-600">
          Nothing waiting in the platform queue for this filter.
        </p>
      )}

      {data && data.items.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b text-xs uppercase tracking-wide text-gray-500">
              <tr>
                <th className="py-2 pr-3">Code</th>
                <th className="py-2 pr-3">Class</th>
                <th className="py-2 pr-3">Subject</th>
                <th className="py-2 pr-3">Source</th>
                <th className="py-2 pr-3">Question</th>
                <th className="py-2 pr-3">Actions</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((item) => (
                <tr key={item.id} className="border-b align-top">
                  <td className="py-2 pr-3 font-mono text-xs">{item.code}</td>
                  <td className="py-2 pr-3">
                    {item.unassigned ? (
                      <div>
                        <span className="rounded bg-amber-100 px-1.5 py-0.5 text-xs font-medium text-amber-900">
                          {item.flag}
                        </span>
                        <select
                          className="input mt-1 block"
                          value={classChoice[item.id] ?? ''}
                          onChange={(e) =>
                            setClassChoice({ ...classChoice, [item.id]: Number(e.target.value) })
                          }
                        >
                          <option value="">Choose class</option>
                          {CLASSES.map((c) => (
                            <option key={c} value={c}>
                              {c}
                            </option>
                          ))}
                        </select>
                        <button className="btn-ghost mt-1 text-xs" disabled={busy} onClick={() => setClass(item)}>
                          Set class only
                        </button>
                      </div>
                    ) : (
                      item.class_level
                    )}
                  </td>
                  <td className="py-2 pr-3">{item.subject ?? '—'}</td>
                  <td className="py-2 pr-3 text-xs">
                    <div className="font-medium">{item.source_dataset}</div>
                    <div className="text-gray-500">{item.upstream_source_name ?? ''}</div>
                    {item.source_note && <div className="mt-1 text-gray-600">{item.source_note}</div>}
                  </td>
                  <td className="max-w-md py-2 pr-3" dir="auto">
                    {item.stem}
                  </td>
                  <td className="py-2 pr-3">
                    <div className="flex flex-col gap-1">
                      <button className="btn-primary text-xs" disabled={busy} onClick={() => approve(item)}>
                        Confirm
                      </button>
                      <button className="btn-ghost text-xs" disabled={busy} onClick={() => reject(item)}>
                        Reject
                      </button>
                      <button className="btn-ghost text-xs" disabled={busy} onClick={() => skip(item)}>
                        Skip
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="mt-3 flex items-center gap-3 text-sm">
            <button className="btn-ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </button>
            <span>
              Page {data.page} of {data.pages} · {data.total} waiting
            </span>
            <button className="btn-ghost" disabled={page >= data.pages} onClick={() => setPage(page + 1)}>
              Next
            </button>
          </div>
        </div>
      )}

      <section className="mt-8 rounded-md border border-slate-200 bg-slate-50 p-4 text-sm">
        <h2 className="font-semibold text-gray-900">Audit export</h2>
        <p className="mt-1 text-xs text-gray-600">
          Every platform review action in a calendar month (UTC), as CSV. Read-only.
        </p>
        <div className="mt-2 flex items-end gap-2">
          <label>
            <span className="block text-xs font-semibold text-gray-600">Month</span>
            <input
              className="input"
              type="month"
              value={auditMonth}
              onChange={(e) => setAuditMonth(e.target.value)}
            />
          </label>
          <button
            className="btn-ghost"
            disabled={!auditMonth}
            onClick={() => api.superReviewExportAudit(auditMonth).catch((e) => setError(e.message))}
          >
            Download CSV
          </button>
        </div>
      </section>

      <p className="mt-6 text-xs text-gray-500">
        Override is not available on this page. Its meaning is still to be decided.
      </p>
    </main>
  );
}
