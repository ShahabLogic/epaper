'use client';

/**
 * /super/purges — the takedown log. SuperAdmin only. Append-only (R-48): rows are never
 * edited or removed, including dry runs, so an unanswered request stays on the record.
 */
import { useEffect, useState } from 'react';
import Nav from '@/components/nav';
import { api } from '@/lib/api';
import { useRequireRole } from '@/lib/session';
import type { SourcePurgeRow } from '@/lib/types';

const ACTION_STYLE: Record<string, string> = {
  dry_run: 'bg-sky-100 text-sky-800',
  purge: 'bg-amber-100 text-amber-900',
  reinstate: 'bg-emerald-100 text-emerald-800',
};

export default function PurgeLogPage() {
  const user = useRequireRole('super_admin');
  const [rows, setRows] = useState<SourcePurgeRow[]>([]);
  const [filter, setFilter] = useState('');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!user) return;
    api.superPurges(filter || undefined).then(setRows).catch((e) => setError(e.message));
  }, [user, filter]);

  if (!user) return null;

  return (
    <main className="mx-auto max-w-6xl px-4 py-8">
      <Nav title="Purge log" subtitle="Platform · append-only" />
      <div className="mb-4 flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-2">
          <span className="text-gray-600">Source</span>
          <input
            className="input w-72 py-1"
            placeholder="all sources"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            aria-label="Filter by source id"
          />
        </label>
      </div>
      {error && <p className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
      <div className="card overflow-x-auto p-0">
        <table className="w-full text-xs" data-testid="purge-log">
          <thead className="bg-gray-50 text-left uppercase tracking-wide text-gray-500">
            <tr>
              <th className="px-3 py-2">#</th>
              <th className="px-3 py-2">When</th>
              <th className="px-3 py-2">Action</th>
              <th className="px-3 py-2">Source</th>
              <th className="px-3 py-2 text-right">Questions</th>
              <th className="px-3 py-2">Requester</th>
              <th className="px-3 py-2">Reason</th>
              <th className="px-3 py-2">By</th>
              <th className="px-3 py-2">Manifest</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} className="border-t border-gray-100 align-top" data-testid="purge-row">
                <td className="px-3 py-2">{r.id}</td>
                <td className="px-3 py-2 whitespace-nowrap">{new Date(r.created_at).toLocaleString('en-PK')}</td>
                <td className="px-3 py-2">
                  <span className={`badge ${ACTION_STYLE[r.action] ?? 'bg-gray-100'}`}>{r.action.replace('_', ' ')}</span>
                </td>
                <td className="px-3 py-2">
                  <div>{r.resolved_source_name}</div>
                  <div className="font-mono text-[10px] text-gray-500">{r.source_id}</div>
                </td>
                <td className="px-3 py-2 text-right">{r.affected_count}</td>
                <td className="px-3 py-2">{r.requester ?? '—'}</td>
                <td className="px-3 py-2 max-w-xs">{r.reason}</td>
                <td className="px-3 py-2">{r.actor_email}</td>
                <td className="px-3 py-2 font-mono text-[10px] break-all">{r.manifest_hash.slice(0, 16)}…</td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={9} className="px-3 py-4 text-gray-500">No takedown actions recorded.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </main>
  );
}
