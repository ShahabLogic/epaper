'use client';

/**
 * /licenses — the public licence record.
 *
 * No account required: every generated paper links here from its "About This Paper"
 * page, so a parent, a head teacher or a board officer can open it cold. It lists
 * every third-party source we hold, its licence and licence URL, the attribution
 * wording that must travel with the content, and — separately — the sources we
 * deliberately do not hold, with the reason.
 */
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { api } from '@/lib/api';
import type { LicensesResponse } from '@/lib/types';

const TIER_LABEL: Record<string, string> = {
  A: 'Tier A · in the shared bank',
  B: 'Tier B · quarantined, opt-in per school',
  'A+B': 'Tier A + Tier B',
  C: 'internal',
  reference: 'reference only',
};

export default function LicensesPage() {
  const [data, setData] = useState<LicensesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.licenses().then(setData).catch((e) => setError(e.message));
  }, []);

  return (
    <main className="mx-auto max-w-4xl px-5 py-10">
      <header className="mb-6">
        <h1 className="text-3xl font-bold text-gray-900">Licences &amp; sources</h1>
        <p className="mt-1 text-sm text-gray-600">
          Every question in this system records where it came from. This page is the
          complete record, and it is what each generated paper links to from its
          &ldquo;About This Paper&rdquo; section.
        </p>
      </header>

      {error && (
        <p className="mb-4 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">
          {error}
        </p>
      )}

      {!data && !error && <p className="text-sm text-gray-500">Loading the licence record…</p>}

      {data && (
        <>
          <section className="mb-8">
            <h2 className="mb-2 text-lg font-semibold text-gray-900">Sources we hold</h2>
            <div className="space-y-3">
              {data.sources.map((s) => (
                <article
                  key={s.key}
                  id={s.key}
                  className="rounded-lg border border-gray-200 bg-white p-4"
                >
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <h3 className="text-base font-semibold text-gray-900">{s.name}</h3>
                    <span className="rounded bg-gray-100 px-2 py-0.5 text-[11px] font-medium text-gray-600">
                      {TIER_LABEL[s.tier] ?? s.tier}
                    </span>
                  </div>
                  {s.summary_line ? <p className="mt-1 text-sm text-gray-800">{s.summary_line}</p> : null}
                  <p className="mt-1 text-sm text-gray-700">{s.what}</p>

                  <dl className="mt-3 grid gap-1 text-sm sm:grid-cols-2">
                    <div>
                      <dt className="font-medium text-gray-600">Licence</dt>
                      <dd>
                        {s.license}
                        {s.license_url && (
                          <>
                            {' · '}
                            <a
                              className="text-sky-700 underline"
                              href={s.license_url}
                              target="_blank"
                              rel="noreferrer noopener"
                            >
                              licence text
                            </a>
                          </>
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt className="font-medium text-gray-600">Questions held</dt>
                      <dd>
                        {s.question_count.toLocaleString()}
                        {(s.pending_review_count ?? 0) > 0 && (
                          <span className="block text-gray-600">
                            {(s.pending_review_count ?? 0).toLocaleString()} pending review
                          </span>
                        )}
                        {s.quarantined_count > 0 && (
                          <span className="text-gray-500">
                            {' '}
                            ({s.quarantined_count.toLocaleString()} quarantined)
                          </span>
                        )}
                      </dd>
                    </div>
                    <div className="sm:col-span-2">
                      <dt className="font-medium text-gray-600">Source</dt>
                      <dd>
                        {s.source_url ? (
                          <a
                            className="break-all text-sky-700 underline"
                            href={s.source_url}
                            target="_blank"
                            rel="noreferrer noopener"
                          >
                            {s.source_url}
                          </a>
                        ) : (
                          '—'
                        )}
                      </dd>
                    </div>
                  </dl>

                  <div className="mt-3 rounded bg-gray-50 p-3">
                    <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                      Required attribution
                    </p>
                    <p className="mt-1 text-sm text-gray-800">{s.attribution_text}</p>
                  </div>

                  {s.statement_of_limitation && (
                    <p className="mt-3 text-xs text-gray-600">
                      <strong>Limitation:</strong> {s.statement_of_limitation}
                    </p>
                  )}
                </article>
              ))}
            </div>
          </section>

          <section className="mb-8">
            <h2 className="mb-2 text-lg font-semibold text-gray-900">
              Sources we deliberately do not hold
            </h2>
            <p className="mb-3 text-sm text-gray-600">
              Publishing the exclusions is part of the record: these were considered and
              rejected, so nobody has to re-litigate the decision.
            </p>
            <ul className="space-y-2">
              {data.excluded_sources.map((e) => (
                <li key={e.key} className="rounded-lg border border-gray-200 bg-white p-3">
                  <p className="text-sm font-semibold text-gray-900">{e.name}</p>
                  <p className="text-sm text-gray-700">{e.reason}</p>
                  {e.source_url && (
                    <a
                      className="break-all text-xs text-sky-700 underline"
                      href={e.source_url}
                      target="_blank"
                      rel="noreferrer noopener"
                    >
                      {e.source_url}
                    </a>
                  )}
                </li>
              ))}
            </ul>
          </section>

          <footer className="rounded-lg border border-gray-200 bg-gray-50 p-4 text-xs text-gray-600">
            <p>
              Licence facts reviewed {data.last_reviewed ?? '—'}.{' '}
              {data.statement_of_limitation}
            </p>
            <p className="mt-2">
              A dataset licence covers the compilation, not necessarily the underlying
              questions. Board past papers are a grey area under the Copyright Ordinance
              1962 and are treated here as reference material.
            </p>
            <p className="mt-2">
              <Link className="text-sky-700 underline" href="/login">
                Sign in
              </Link>{' '}
              to generate a paper.
            </p>
          </footer>
        </>
      )}
    </main>
  );
}
