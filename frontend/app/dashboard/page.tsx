'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { api, auth } from '@/lib/api';
import Nav from '@/components/nav';
import type { CognitiveSplit, Paper, Pattern, Question, SchemeStatus } from '@/lib/types';

const NO_SPEC_TOOLTIP = 'This pattern has no published cognitive spec — using chapter-only selection';
const COG_BAR: Record<'K' | 'U' | 'A', { label: string; cls: string }> = {
  K: { label: 'Knowledge', cls: 'bg-sky-500' },
  U: { label: 'Understanding', cls: 'bg-violet-500' },
  A: { label: 'Application', cls: 'bg-emerald-600' },
};

const ITEM_LABEL: Record<string, string> = { mcq: 'MCQ', short: 'Short', long: 'Long' };
const TIER_BADGE: Record<string, string> = {
  A: 'bg-emerald-100 text-emerald-800',
  B: 'bg-amber-100 text-amber-800',
  C: 'bg-sky-100 text-sky-800',
};
const TIER_LABEL: Record<string, string> = { A: 'Tier A · UrduMMLU', B: 'Tier B', C: 'Authored' };

/** Does this pattern still govern the exam the students will sit? */
const SCHEME_CHIP: Record<SchemeStatus, { label: string; cls: string }> = {
  current: { label: 'current scheme', cls: 'bg-emerald-600 text-white' },
  superseded: { label: 'superseded — earlier scheme', cls: 'bg-red-100 text-red-700' },
  house: { label: 'house scheme — no board document', cls: 'bg-slate-200 text-slate-700' },
  provisional: { label: 'provisional', cls: 'bg-amber-100 text-amber-800' },
};

/**
 * The collapsed card has one line to tell you whether a pattern is safe to use.
 * The chip copy above is the honest wording, but "house scheme — no board
 * document" does not fit beside the pattern name, so the summary carries the
 * short form and the full sentence stays in the expanded detail.
 */
/** Height of the sticky action bar, in px. The page reserves it as bottom padding. */
const STICKY_H = 72;

const SCHEME_SHORT: Record<SchemeStatus, string> = {
  current: 'current',
  superseded: 'superseded',
  house: 'house scheme',
  provisional: 'provisional',
};

export default function DashboardPage() {
  const [patterns, setPatterns] = useState<Pattern[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  /**
   * Which card is showing its provenance detail.
   *
   * Deliberately separate from `selected`. They were the same thing once, and
   * that is why the Generate button sat 2.2 screens down on a 1366×768 laptop:
   * every card rendered its section table, authority note, basis and sources at
   * all times, whether or not anyone was reading them. Selecting a pattern is
   * the decision; expanding one is a request for detail, and only one can be
   * open at a time.
   */
  const [expanded, setExpanded] = useState<string | null>(null);
  const [counts, setCounts] = useState<{ mcq: number; short: number; long: number } | null>(null);
  const [schoolName, setSchoolName] = useState(
    () => auth.user?.school_name || 'Shaheen Academy, Lahore',
  );
  const [session, setSession] = useState('1st Term Examination');
  const [watermark, setWatermark] = useState('SHAHEEN ACADEMY');
  const [showKey, setShowKey] = useState(true);
  // Package B — cognitive (K/U/A) matching. Off by default; only offered where the
  // selected pattern publishes a TOS split.
  const [matchCognitive, setMatchCognitive] = useState(false);
  const [cogMode, setCogMode] = useState<'strict' | 'inclusive'>('inclusive');
  const [seed, setSeed] = useState<string>('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);
  const [papers, setPapers] = useState<Paper[]>([]);

  useEffect(() => {
    if (!auth.token) {
      window.location.href = '/login';
      return;
    }
    /**
     * A platform administrator has no school, and every endpoint this page reads
     * is school-scoped — patterns, the three question counts, the paper list.
     * Rendering the workspace for them produced a form that could never be
     * submitted and five 403s on every visit. `landingFor()` already sends them
     * to /super after login; this covers arriving here by typing the URL or
     * following an old link, and it happens before `setReady`, so the teacher
     * workspace is never drawn for them at all.
     */
    if (auth.user?.role === 'super_admin') {
      window.location.href = '/super';
      return;
    }
    setReady(true);
    api
      .patterns()
      .then((ps) => {
        setPatterns(ps);
        // never silently pick: default comes from the data, and the teacher can change it
        setSelected(ps.find((p) => p.is_default)?.code ?? ps[0]?.code ?? null);
      })
      .catch((e) => setError(e.message));
    Promise.all([
      api.questions({ item_type: 'mcq' }),
      api.questions({ item_type: 'short' }),
      api.questions({ item_type: 'long' }),
    ])
      .then(([a, b, c]) => setCounts({ mcq: a.length, short: b.length, long: c.length }))
      .catch((e) => setError(e.message));
    // A failed load must say so. Swallowing it rendered an unreachable API as "no papers".
    api.papers().then(setPapers).catch((e) => setError(`Could not load your papers: ${e.message}`));
  }, []);

  const onGenerate = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const paper = await api.generate({
        pattern_code: selected ?? patterns[0].code,
        school_name: schoolName,
        session_label: session,
        watermark_text: watermark,
        show_answer_key: showKey,
        ...(seed.trim() ? { seed: Number(seed) } : {}),
        // only when the pattern being generated actually carries a TOS split — the toggle is
        // disabled otherwise, and a stale "on" must not reach the API as a 422
        ...(matchCognitive && patterns.find((p) => p.code === (selected ?? patterns[0].code))?.cognitive_spec
          ? { match_cognitive: true, cognitive_mode: cogMode }
          : {}),
      });
      window.location.href = `/paper/${paper.id}`;
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Generation failed');
      setBusy(false);
    }
    // `selected` must be a dependency. It was not, so useCallback kept handing
    // the button the closure from first render, where `selected` was still null
    // — and `selected ?? patterns[0].code` quietly generated the default pattern
    // no matter which card the teacher had picked. The cards lit up correctly,
    // which is why this survived: the UI agreed with the teacher and the API
    // disagreed with both.
  }, [patterns, selected, schoolName, session, watermark, showKey, seed, matchCognitive, cogMode]);

  if (!ready) return null;
  const teacher = auth.teacher;
  const selectedPattern = patterns.find((p) => p.code === selected) ?? null;
  const cogSpec = selectedPattern?.cognitive_spec ?? null;
  const cogAvailable = !!cogSpec;
  // Requested K/U/A totals across the pattern's sections. Live: recomputed on every
  // render, so the bar moves with the pattern and with the toggle.
  const cogTotals: CognitiveSplit = { K: 0, U: 0, A: 0 };
  if (cogSpec) {
    for (const split of Object.values(cogSpec.sections)) {
      cogTotals.K += split.K;
      cogTotals.U += split.U;
      cogTotals.A += split.A;
    }
  }
  const cogSum = cogTotals.K + cogTotals.U + cogTotals.A;

  return (
    <main
      className="mx-auto max-w-5xl px-4 py-8"
      // the bar is fixed, so the page has to reserve its room or the last card
      // sits underneath it where no one can read it or click it
      style={selectedPattern ? { paddingBottom: STICKY_H + 24 } : undefined}
    >
      <Nav title="Generate a paper" subtitle="Teacher workspace" />

      {counts && (
        <section className="mb-6 grid grid-cols-3 gap-3">
          {(['mcq', 'short', 'long'] as const).map((k) => (
            <div key={k} className="card p-4">
              <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                {ITEM_LABEL[k]}
              </p>
              <p className="mt-1 text-2xl font-bold text-brand-700">{counts[k]}</p>
              <p className="text-xs text-gray-500">questions in bank</p>
            </div>
          ))}
        </section>
      )}

      {error && (
        <p className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>
      )}

      <section className="card p-6">
        <h2 className="mb-1 text-lg font-semibold">Generate a paper</h2>
        <p className="mb-3 text-sm text-gray-600">
          Pick the pattern you want, then generate. Each one states how far it has been verified and
          against what — never assume, because the boards themselves circulate more than one scheme.
        </p>

        {patterns.map((p) => (
          <div
            key={p.code}
            role="radio"
            aria-checked={selected === p.code}
            aria-expanded={expanded === p.code}
            tabIndex={0}
            onClick={() => {
              setSelected(p.code);
              setExpanded(expanded === p.code ? null : p.code);
            }}
            onKeyDown={(ev) => {
              if (ev.key === 'Enter' || ev.key === ' ') {
                ev.preventDefault();
                setSelected(p.code);
                setExpanded(expanded === p.code ? null : p.code);
              }
            }}
            className={`mb-1.5 cursor-pointer rounded-md border-2 px-4 py-2.5 transition-colors ${
              selected === p.code
                ? 'border-emerald-600 bg-emerald-50/40'
                : 'border-gray-200 bg-gray-50 hover:border-gray-300'
            }`}
          >
            {/* ---- summary row: one line, so all three fit above the fold ---- */}
            <div className="flex items-center gap-3">
              <span
                className={`inline-block h-3.5 w-3.5 shrink-0 rounded-full border-2 ${
                  selected === p.code ? 'border-emerald-600 bg-emerald-600' : 'border-gray-400'
                }`}
                aria-hidden="true"
              />
              <span className="truncate font-semibold text-gray-900">{p.name}</span>
              {p.is_default && (
                <span className="shrink-0 rounded bg-gray-800 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-white">
                  default
                </span>
              )}
              <span className="ml-auto shrink-0 text-xs text-gray-600">
                Theory {p.total_marks} marks · {p.duration_minutes} min
              </span>
              <span
                className={`badge shrink-0 ${
                  p.status === 'verified'
                    ? 'bg-emerald-600 text-white'
                    : p.status.startsWith('verified')
                      ? 'bg-emerald-100 text-emerald-800'
                      : 'bg-amber-100 text-amber-800'
                }`}
              >
                {p.status.startsWith('verified · official') ? '★ ' : ''}
                {SCHEME_SHORT[p.scheme_status]}
              </span>
              <span className="shrink-0 text-xs text-gray-400" aria-hidden="true">
                {expanded === p.code ? '▾' : '▸'}
              </span>
            </div>

            {/* ---- detail: provenance, only for the card you opened ---- */}
            {expanded === p.code && (
              <div className="mt-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <p className="text-xs text-gray-600">
                    {p.board} · Class {p.class_level} · Theory {p.total_marks} marks ·{' '}
                    {p.duration_minutes} min
                    {p.practical_marks ? ` · Practical ${p.practical_marks}` : ''}
                  </p>
                  <span className={`badge ${SCHEME_CHIP[p.scheme_status].cls}`}>
                    {SCHEME_CHIP[p.scheme_status].label}
                  </span>
                </div>
                <p className="mt-1 text-xs text-gray-600">
                  <span
                    className={`badge ${
                      p.status === 'verified'
                        ? 'bg-emerald-600 text-white'
                        : p.status.startsWith('verified')
                          ? 'bg-emerald-100 text-emerald-800'
                          : 'bg-amber-100 text-amber-800'
                    }`}
                  >
                    {p.status.startsWith('verified · official') ? '★ ' : ''}
                    pattern {p.status}
                  </span>
                </p>

            <table className="mt-3 w-full text-sm">
              <thead>
                <tr className="text-left text-xs uppercase tracking-wide text-gray-500">
                  <th className="pb-1">Section</th>
                  <th className="pb-1">Type</th>
                  <th className="pb-1 text-right">To set</th>
                  <th className="pb-1 text-right">Attempt</th>
                  <th className="pb-1 text-right">Marks each</th>
                  <th className="pb-1 text-right">Section marks</th>
                </tr>
              </thead>
              <tbody>
                {p.sections.map((s) => (
                  <tr key={s.code} className="border-t border-gray-200">
                    <td className="py-1 font-medium">
                      {s.code} — {s.title_en}
                      {s.baskets.length > 0 && (
                        <span className="ml-1 text-xs font-normal text-gray-500">
                          ({s.baskets.map((b) => b.label).join(', ')})
                        </span>
                      )}
                    </td>
                    <td className="py-1">{ITEM_LABEL[s.item_type] ?? s.item_type}</td>
                    <td className="py-1 text-right">{s.items_to_set}</td>
                    <td className="py-1 text-right">{s.items_to_attempt}</td>
                    <td className="py-1 text-right">{s.marks_per_item}</td>
                    <td className="py-1 text-right font-semibold">{s.section_marks}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {p.verification_note && (
              <p
                className={`mt-2 text-xs ${
                  p.status.startsWith('verified · official')
                    ? 'text-emerald-800'
                    : p.status.startsWith('verified')
                      ? 'text-emerald-700'
                      : 'text-amber-700'
                }`}
              >
                <strong>How authoritative is this?</strong> {p.verification_note}
              </p>
            )}
            <p className="mt-1 text-xs text-gray-700">
              <strong>Basis:</strong> {p.document_name}
              {p.document_year ? ` — ${p.document_year}` : ''}.{' '}
              {p.document_url ? (
                <a
                  className="underline"
                  href={p.document_url}
                  target="_blank"
                  rel="noreferrer noopener"
                >
                  View the source document ↗
                </a>
              ) : (
                <span className="text-slate-600">
                  No board document exists for this scheme — it is not a board pattern.
                </span>
              )}
            </p>
            {p.source_url && (
              <p className="mt-1 text-xs text-gray-600">
                Source:{' '}
                <a
                  className="underline"
                  href={p.source_url}
                  target="_blank"
                  rel="noreferrer noopener"
                >
                  {p.source_url.replace(/^https?:\/\//, '').slice(0, 74)}
                  {p.source_url.length > 84 ? '…' : ''}
                </a>
                {p.extra_source_urls && p.extra_source_urls.length > 0 && (
                  <>
                    {' '}
                    +{p.extra_source_urls.length} more corroborating source
                    {p.extra_source_urls.length === 1 ? '' : 's'}
                  </>
                )}
              </p>
            )}
            {p.practical_marks > 0 && (
              <p className="mt-1 text-xs text-gray-500">
                Practical {p.practical_marks} marks is assessed separately and is not printed on this theory
                paper.
              </p>
            )}
              </div>
            )}
          </div>
        ))}

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="label" htmlFor="school">
              School / academy name
            </label>
            <input
              id="school"
              className="input"
              value={schoolName}
              onChange={(e) => setSchoolName(e.target.value)}
            />
          </div>
          <div>
            <label className="label" htmlFor="session">
              Examination title
            </label>
            <input
              id="session"
              className="input"
              value={session}
              onChange={(e) => setSession(e.target.value)}
            />
          </div>
          <div>
            <label className="label" htmlFor="wm">
              Watermark text
            </label>
            <input
              id="wm"
              className="input"
              value={watermark}
              onChange={(e) => setWatermark(e.target.value)}
            />
          </div>
          <div>
            <label className="label" htmlFor="seed">
              Random seed (optional — same seed ⇒ same paper)
            </label>
            <input
              id="seed"
              className="input"
              placeholder="leave blank for random"
              value={seed}
              onChange={(e) => setSeed(e.target.value)}
            />
          </div>
        </div>

        {/* One row, so the Generate button keeps its place on a 1366×768 laptop (A2). */}
        <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2">
          <label className="flex items-center gap-2 text-sm text-gray-700">
            <input
              type="checkbox"
              checked={showKey}
              onChange={(e) => setShowKey(e.target.checked)}
              className="h-4 w-4"
            />
            Include the answer-key page in the PDF
          </label>
          <label
            className={`flex items-center gap-2 text-sm ${cogAvailable ? 'text-gray-700' : 'text-gray-400'}`}
            title={cogAvailable ? undefined : NO_SPEC_TOOLTIP}
          >
            <input
              type="checkbox"
              className="h-4 w-4"
              checked={matchCognitive && cogAvailable}
              disabled={!cogAvailable}
              onChange={(e) => setMatchCognitive(e.target.checked)}
              data-testid="cognitive-toggle"
            />
            Match cognitive quotas (SLO)
            {cogAvailable && cogSpec ? (
              <span className="text-xs text-gray-500">· {cogSpec.source.split('—')[0].trim()}</span>
            ) : (
              <span className="text-xs text-gray-400" data-testid="cognitive-no-spec">
                · no published cognitive spec for this pattern
              </span>
            )}
          </label>
        </div>

        {cogAvailable && matchCognitive && (
            <div className="mt-3 space-y-2">
              <div className="flex flex-wrap items-center gap-3 text-xs text-gray-700">
                <span className="font-medium">Mode</span>
                <label className="flex items-center gap-1">
                  <input type="radio" name="cogmode" checked={cogMode === 'inclusive'}
                    onChange={() => setCogMode('inclusive')} />
                  Inclusive (board + authored + inferred)
                </label>
                <label className="flex items-center gap-1">
                  <input type="radio" name="cogmode" checked={cogMode === 'strict'}
                    onChange={() => setCogMode('strict')} />
                  Strict (board + authored only)
                </label>
              </div>
              {cogMode === 'strict' && (
                <p className="text-xs text-amber-800">
                  Strict counts only board and authored tags. Section A will show a shortfall until
                  its questions are reviewed. The report will say so.
                </p>
              )}
              <div data-testid="cognitive-balance">
                <div className="mb-1 text-xs text-gray-600">
                  Requested K/U/A (TOS, {cogSum} items): K {cogTotals.K} · U {cogTotals.U} · A {cogTotals.A}
                </div>
                <div className="flex h-3 w-full overflow-hidden rounded bg-gray-100" role="img"
                  aria-label={`Knowledge ${cogTotals.K}, Understanding ${cogTotals.U}, Application ${cogTotals.A}`}>
                  {(['K', 'U', 'A'] as const).map((L) => (
                    <div key={L} className={COG_BAR[L].cls}
                      style={{ width: `${cogSum ? (100 * cogTotals[L]) / cogSum : 0}%` }} />
                  ))}
                </div>
                <div className="mt-1 flex gap-3 text-[11px] text-gray-500">
                  {(['K', 'U', 'A'] as const).map((L) => (
                    <span key={L}>{COG_BAR[L].label} {cogSum ? Math.round((100 * cogTotals[L]) / cogSum) : 0}%</span>
                  ))}
                </div>
              </div>
            </div>
          )}

        <button className="btn-primary mt-5" onClick={onGenerate} disabled={busy || !selected}>
          {busy ? 'Generating…' : 'Generate paper →'}
        </button>
      </section>

      {papers.length > 0 && (
        <section className="card mt-6 p-5 text-sm">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold">Your papers</h3>
            <span className="text-xs text-gray-500">
              newest first · open one to see its A–Z variants and download DOCX/QTI
            </span>
          </div>
          <div className="divide-y divide-gray-100">
            {papers.slice(0, 20).map((p) => (
              <Link
                key={p.id}
                href={`/paper/${p.id}`}
                className="flex flex-wrap items-center justify-between gap-2 py-2 hover:bg-gray-50"
              >
                <span className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs text-gray-700">{p.code}</span>
                  {p.variant_code && (
                    <span className="badge bg-amber-100 text-amber-900">
                      Variant {p.variant_code}
                    </span>
                  )}
                  <span className="text-gray-800">{p.session_label ?? p.title_en}</span>
                  <span className="text-xs text-gray-500">
                    Class {p.class_level} {p.subject} · {p.total_marks} marks
                  </span>
                </span>
                <span className="text-xs text-gray-400">
                  {new Date(p.created_at).toLocaleDateString()}
                </span>
              </Link>
            ))}
          </div>
          {papers.length > 20 && (
            <p className="mt-2 text-xs text-gray-500">
              Showing the 20 most recent of {papers.length}.
            </p>
          )}
        </section>
      )}

      <section className="card mt-6 p-5 text-sm">
        <h3 className="mb-2 font-semibold">Content licensing</h3>
        <div className="flex flex-wrap gap-2">
          <span className={`badge ${TIER_BADGE.A}`}>{TIER_LABEL.A}</span>
          <span className={`badge ${TIER_BADGE.C}`}>{TIER_LABEL.C}</span>
        </div>
        <p className="mt-3 text-xs text-gray-600">
          Tier B content (third-party MCQ sites) is quarantined and off by default; it is not visible
          anywhere in this slice. Papers containing Tier A questions carry a mandatory attribution
          footer and an “About This Paper” page. See <code>docs/03-seed-content-strategy-FINAL.md</code>.
        </p>
      </section>

      {/*
        Sticky action bar.

        Collapsing the cards brought the inline button to y=745 with nothing
        expanded, which meets the target — but the natural reading order is pick
        a pattern, open it to check where its numbers came from, then generate,
        and an open card pushes the inline button back to y=1037. So the button
        travels with you.

        It appears only once a pattern is selected, so it is not sitting there on
        arrival explaining itself to someone who has not chosen anything yet. It
        carries its own Clear control, because a bar that lets you act on a
        choice should also let you undo that choice without scrolling back up.
        There is no toast system in this app, so there is nothing for it to
        collide with at the bottom of the viewport.
      */}
      {selectedPattern && (
        <div
          className="sticky-action fixed inset-x-0 bottom-0 z-40 border-t border-gray-200 bg-white/95 backdrop-blur"
          style={{ height: STICKY_H }}
          data-testid="sticky-action-bar"
        >
          <div className="mx-auto flex h-full max-w-5xl items-center justify-between gap-3 px-4">
            <div className="min-w-0">
              <p className="truncate text-sm font-medium text-gray-900">
                {selectedPattern.name}
              </p>
              <div className="mt-0.5 flex items-center gap-2">
                <span className="rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-700">
                  {SCHEME_SHORT[selectedPattern.scheme_status]}
                </span>
                <span className="text-xs text-gray-500">
                  Theory {selectedPattern.total_marks} marks · {selectedPattern.duration_minutes} min
                </span>
              </div>
            </div>
            <div className="flex shrink-0 items-center gap-2">
              <button
                className="btn-ghost text-sm"
                onClick={() => {
                  setSelected(null);
                  setExpanded(null);
                }}
                disabled={busy}
              >
                Clear
              </button>
              <button
                className="btn-primary"
                onClick={onGenerate}
                // disabled rather than falling back: `selected ?? patterns[0].code`
                // would quietly generate the first pattern in the list, which is
                // not necessarily the default one
                disabled={busy || !selected}
              >
                {busy ? 'Generating…' : 'Generate paper →'}
              </button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
