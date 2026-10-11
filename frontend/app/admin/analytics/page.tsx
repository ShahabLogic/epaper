'use client';

/**
 * /admin/analytics — what this school's bank and staff look like. SchoolAdmin+.
 *
 * Four things, all computed on the server for this school only:
 *   * the bank's composition (own rows vs the shared board bank);
 *   * a chapter × Bloom heat-map, so a thin cell is visible at a glance;
 *   * question usage (which questions the school's papers draw on most, and how many have
 *     never been used);
 *   * per-teacher stats (papers made and downloaded, questions authored, flags raised).
 *
 * Read-only. Nothing here changes a question or a paper.
 */
import { useEffect, useState } from 'react';
import Nav from '@/components/nav';
import { api } from '@/lib/api';
import { useRequireRole } from '@/lib/session';
import type { AnalyticsPayload } from '@/lib/types';

const ROLE_NAME: Record<string, string> = { school_admin: 'School admin', teacher: 'Teacher' };

function when(iso: string | null): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleDateString('en-PK', { dateStyle: 'medium' });
}

/** Cell shade: 0 is blank, the busiest cell is fully saturated. */
function shade(n: number, max: number): string {
  if (n === 0 || max === 0) return 'transparent';
  return `rgba(14, 116, 144, ${(0.12 + 0.88 * (n / max)).toFixed(2)})`;
}

export default function AnalyticsPage() {
  const user = useRequireRole('school_admin');
  const [data, setData] = useState<AnalyticsPayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (user) api.analytics().then(setData).catch((e) => setError(e.message));
  }, [user]);

  if (!user) return null;

  return (
    <main className="mx-auto max-w-6xl px-4 py-8">
      <Nav title="Analytics" subtitle="This school only" />
      {error && <p className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
      {!data && !error && <p className="text-sm text-gray-500">Loading…</p>}

      {data && (
        <>
          {/* -------------------------------------------------- bank composition */}
          <section className="card mb-5 p-4" data-testid="analytics-bank">
            <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-600">The bank</h2>
            <div className="grid gap-3 sm:grid-cols-4">
              {[
                ['Questions you can use', data.bank.visible],
                ['Shared board bank', data.bank.shared],
                ['Written by this school', data.bank.own],
                ['Archived by this school', data.bank.archived_own],
              ].map(([label, n]) => (
                <div key={label as string} className="rounded border border-gray-200 p-3">
                  <p className="text-xs text-gray-500">{label}</p>
                  <p className="text-2xl font-semibold text-gray-900">{n}</p>
                </div>
              ))}
            </div>
          </section>

          {/* -------------------------------------------------- heat-map */}
          <section className="card mb-5 p-4" data-testid="analytics-heatmap">
            <h2 className="mb-1 text-sm font-semibold uppercase tracking-wide text-gray-600">
              Coverage by chapter and Bloom level
            </h2>
            <p className="mb-3 text-xs text-gray-500">
              Each cell counts the questions you can use. A blank cell is a gap in the bank.
            </p>
            <div className="overflow-x-auto">
              <table className="w-full border-separate border-spacing-1 text-xs">
                <thead>
                  <tr>
                    <th className="p-1 text-left font-medium text-gray-500">Chapter</th>
                    {data.heatmap.bloom_levels.map((b) => (
                      <th key={b.level} className="p-1 text-center font-medium text-gray-500">
                        {b.level} · {b.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.heatmap.chapters.map((c, ci) => (
                    <tr key={c.chapter_no}>
                      <td className="p-1 text-gray-700">
                        Ch {c.chapter_no} · {c.title}
                      </td>
                      {data.heatmap.cells[ci].map((n, bi) => (
                        <td
                          key={bi}
                          className="h-10 rounded text-center font-mono text-gray-900"
                          style={{ backgroundColor: shade(n, data.heatmap.max), border: '1px solid #e5e7eb' }}
                          data-testid="heat-cell"
                          data-count={n}
                        >
                          {n}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <div className="grid gap-5 lg:grid-cols-2">
            {/* -------------------------------------------------- usage */}
            <section className="card p-4" data-testid="analytics-usage">
              <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-600">Question usage</h2>
              <p className="mb-3 text-sm text-gray-700">
                {data.usage.papers} papers · {data.usage.questions_used} questions used at least once ·{' '}
                {data.usage.never_used} never used
              </p>
              {data.usage.top.length === 0 ? (
                <p className="text-xs text-gray-500">No paper has drawn on a question yet.</p>
              ) : (
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-left text-gray-500">
                      <th className="py-1">Code</th>
                      <th className="py-1">Chapter</th>
                      <th className="py-1">Type</th>
                      <th className="py-1 text-right">Used</th>
                      <th className="py-1">Last used</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.usage.top.map((q) => (
                      <tr key={q.id} className="border-t border-gray-100">
                        <td className="py-1 font-mono">{q.code}</td>
                        <td className="py-1">{q.chapter_no}</td>
                        <td className="py-1">{q.item_type}</td>
                        <td className="py-1 text-right">{q.usage_count}</td>
                        <td className="py-1">{when(q.last_used_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>

            {/* -------------------------------------------------- teachers */}
            <section className="card p-4" data-testid="analytics-teachers">
              <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-gray-600">Staff</h2>
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-left text-gray-500">
                    <th className="py-1">Name</th>
                    <th className="py-1 text-right">Papers</th>
                    <th className="py-1 text-right">Downloaded</th>
                    <th className="py-1 text-right">Authored</th>
                    <th className="py-1 text-right">Flags</th>
                    <th className="py-1">Last paper</th>
                  </tr>
                </thead>
                <tbody>
                  {data.teachers.map((t) => (
                    <tr key={t.user_id} className="border-t border-gray-100" data-testid="teacher-row">
                      <td className="py-1">
                        {t.full_name}
                        <span className="block text-[11px] text-gray-500">
                          {ROLE_NAME[t.role] ?? t.role} · {t.email}
                        </span>
                      </td>
                      <td className="py-1 text-right">{t.papers_created}</td>
                      <td className="py-1 text-right">{t.papers_exported}</td>
                      <td className="py-1 text-right">{t.questions_authored}</td>
                      <td className="py-1 text-right">{t.flags_raised}</td>
                      <td className="py-1">{when(t.last_paper_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-3 text-[11px] text-gray-500">
                “Downloaded” counts papers with at least one download. We do not count individual downloads.
              </p>
            </section>
          </div>
          <p className="mt-5 text-[11px] text-gray-500">Generated {new Date(data.generated_at).toLocaleString('en-PK')}</p>
        </>
      )}
    </main>
  );
}
