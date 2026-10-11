'use client';

import { Fragment, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { api, auth, downloadAuthed } from '@/lib/api';
import { REMOVED_NOTICE, clean, isUrdu } from '@/lib/text';
import type { Paper, PaperSection, VariantSet } from '@/lib/types';
import PaperVersions from '@/components/paper-versions';

const ROMAN = ['i','ii','iii','iv','v','vi','vii','viii','ix','x','xi','xii'];

/** Lay a section out the way it is printed: each basket is a labelled sub-question
 *  (Q.2 with parts i–viii, Q.5 with parts (a)/(b)) rather than one flat list. */
function layOutSection(s: PaperSection) {
  const seen: Record<string, number> = {};
  let qNo = 0;
  return s.items.map((it) => {
    const blk = it.block_label ?? '';
    qNo += 1;
    seen[blk] = (seen[blk] ?? 0) + 1;
    const within = seen[blk];
    const label =
      blk && s.code === 'C' ? blk
      : blk && s.code === 'B' ? `${ROMAN[within - 1] ?? within}.`
      : `Q${qNo}.`;
    return { it, label, startsBlock: !!blk && within === 1, blk, attempt: it.block_attempt };
  });
}

export default function PaperPreviewPage({ params }: { params: { id: string } }) {
  const [paper, setPaper] = useState<Paper | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showKey, setShowKey] = useState(true);
  const [ready, setReady] = useState(false);
  // --- Slice 5: the variant family -----------------------------------------
  const [family, setFamily] = useState<VariantSet | null>(null);
  const [variantCount, setVariantCount] = useState(3);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  // --- Slice 7: version history ------------------------------------------
  const [versionsReload, setVersionsReload] = useState(0);

  useEffect(() => {
    if (!auth.token) {
      window.location.href = '/login';
      return;
    }
    setReady(true);
    api
      .paper(Number(params.id))
      .then((p) => {
        setPaper(p);
        setShowKey(p.show_answer_key);
      })
      .catch((e) => setError(e.message));
    api.variants(Number(params.id)).then(setFamily).catch(() => setFamily(null));
  }, [params.id]);

  const stats = useMemo(() => {
    if (!paper) return null;
    const all = paper.sections.flatMap((s) => s.items);
    return {
      total: all.length,
      tierA: all.filter((i) => i.tier === 'A').length,
      authored: all.filter((i) => i.tier === 'C').length,
    };
  }, [paper]);

  async function generateVariants() {
    if (!paper) return;
    setBusy(true);
    setNotice(null);
    setError(null);
    try {
      // generating from any member extends the same family and returns the whole set,
      // so the number *added* is the difference — not the size of the family
      const before = family ? 1 + family.variants.length : 1;
      const next = await api.createVariants(paper.id, variantCount);
      setFamily(next);
      const added = 1 + next.variants.length - before;
      setNotice(
        `Added ${added} variant${added === 1 ? '' : 's'} — this family now has ` +
          `${1 + next.variants.length} papers. ` +
          (next.fully_disjoint
            ? 'Every paper uses a different set of questions.'
            : 'Some questions repeat across variants — see the overlap above.'),
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const fileBase = paper ? `${paper.code}${paper.variant_code ? `-${paper.variant_code}` : ''}` : 'paper';

  async function download(url: string, filename: string, inTab = false) {
    setError(null);
    try {
      await downloadAuthed(url, filename, { openInTab: inTab });
      setVersionsReload((n) => n + 1);   // every download is recorded as a version
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Download failed');
    }
  }

  if (!ready) return null;

  return (
    <main className="mx-auto max-w-4xl px-4 py-8">
      <header className="mb-5 flex flex-wrap items-center justify-between gap-3 print:hidden">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Paper Preview</h1>
          {paper && (
            <p className="flex flex-wrap items-center gap-2 text-sm text-gray-600">
              <span className="font-mono">{paper.code}</span> · {paper.title_en} · seed{' '}
              <span className="font-mono">{paper.shuffle_seed}</span>
              {paper.variant_code && (
                <span className="badge bg-amber-100 font-bold text-amber-900">
                  VARIANT {paper.variant_code}
                </span>
              )}
              {paper.chapter_filter && (
                <span className="badge bg-gray-100 text-gray-700">
                  Chapters {paper.chapter_filter}
                </span>
              )}
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <Link href="/dashboard" className="btn-ghost">
            ← Dashboard
          </Link>
          {paper && (
            <>
              <button className="btn-ghost" onClick={() => setShowKey((v) => !v)}>
                {showKey ? 'Hide answers' : 'Show answers'}
              </button>
              <button
                className="btn-ghost"
                onClick={() => void download(api.docxUrl(paper.id), `${fileBase}.docx`)}
                title="An editable Word copy. Carries the same attribution, source table and licence link as the PDF."
              >
                ⬇ DOCX
              </button>
              <button
                className="btn-ghost"
                onClick={() => void download(api.qtiUrl(paper.id), `${fileBase}.qti.zip`)}
                title="QTI 2.1 package for Moodle, Canvas or any other LMS."
              >
                ⬇ QTI
              </button>
              <button
                className="btn-primary"
                onClick={() => void download(api.pdfUrl(paper.id), `${fileBase}.pdf`, true)}
              >
                ⬇ Download PDF
              </button>
            </>
          )}
        </div>
      </header>

      {error && (
        <p className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>
      )}

      {!paper && !error && <p className="text-sm text-gray-500">Loading paper…</p>}

      {paper && (
        <PaperVersions
          paper={paper}
          reloadKey={versionsReload}
          onPaperChanged={(next) => {
            setPaper(next);
            setShowKey(next.show_answer_key);
          }}
        />
      )}

      {paper && family && (
        <section data-testid="variant-panel" className="card mb-5 p-4 text-sm print:hidden">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold text-gray-900">Variants A–Z</h2>
            <span className="text-xs text-gray-500">
              {family.total_letters_used === 0
                ? 'One paper so far'
                : `${family.total_letters_used} of 26 papers`}
            </span>
          </div>

          <p className="mb-3 text-xs text-gray-600">
            A variant is a second draw from the same pattern — same sections, same marks,
            different questions where the bank allows — so a class split across rows is not
            all sitting the same paper. Each one is printed with its letter on the cover.
          </p>

          {family.total_letters_used > 0 && (
            <div data-testid="variant-chips" className="mb-3 flex flex-wrap gap-2">
              {[family.base, ...family.variants].map((p) => {
                const row = family.overlap.find((o) => o.paper_id === p.id);
                const isHere = p.id === paper.id;
                return (
                  <Link
                    key={p.id}
                    href={`/paper/${p.id}`}
                    className={`rounded-md border px-3 py-1.5 text-xs ${
                      isHere
                        ? 'border-emerald-700 bg-emerald-700 text-white'
                        : 'border-gray-300 bg-white text-gray-700 hover:border-emerald-600'
                    }`}
                    title={
                      row
                        ? `${row.unique_count} of ${row.question_count} questions unique to this paper`
                        : undefined
                    }
                  >
                    <b>Variant {p.variant_code ?? '—'}</b>
                    {row && (
                      <span className={isHere ? 'text-emerald-50' : 'text-gray-500'}>
                        {' '}
                        · {row.unique_count}/{row.question_count} own
                      </span>
                    )}
                  </Link>
                );
              })}
            </div>
          )}

          {family.total_letters_used > 0 && !family.fully_disjoint && (
            <div
              data-testid="variant-overlap"
              className="mb-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900"
            >
              <b>These papers share questions.</b> Your bank does not hold enough items for
              this many fully independent papers, so where it ran out the draw reused items
              rather than printing a paper with gaps.
              <ul className="mt-1 space-y-0.5">
                {family.overlap
                  .filter((o) => o.shared.length)
                  .map((o) => (
                    <li key={o.paper_id}>
                      Variant {o.variant_code ?? '—'}: {o.shared.length} shared —{' '}
                      {o.shared.slice(0, 3).map((s) => s.code).join(', ')}
                      {o.shared.length > 3 ? '…' : ''}
                    </li>
                  ))}
              </ul>
              Add questions to the bank (or ask for fewer variants) to get fully separate papers.
            </div>
          )}

          {family.fully_disjoint && family.variants.length > 0 && (
            <p className="mb-3 rounded-md bg-emerald-50 px-3 py-2 text-xs text-emerald-900">
              Every paper in this family uses a different set of questions.
            </p>
          )}

          {notice && (
            <p className="mb-3 rounded-md bg-sky-50 px-3 py-2 text-xs text-sky-900">{notice}</p>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <label className="text-xs text-gray-600" htmlFor="variant-count">
              How many more?
            </label>
            <select
              id="variant-count"
              className="input w-24"
              value={variantCount}
              onChange={(e) => setVariantCount(Number(e.target.value))}
            >
              {[1, 2, 3, 4, 5, 6, 8, 10, 13, 20, 26].map((n) => (
                <option key={n} value={n} disabled={n > Math.max(1, family.letters_remaining.length)}>
                  {n}
                </option>
              ))}
            </select>
            <button
              className="btn-primary"
              onClick={generateVariants}
              disabled={busy || family.letters_remaining.length === 0}
            >
              {busy ? 'Drawing…' : 'Generate variants'}
            </button>
            {family.letters_remaining.length === 0 && (
              <span className="text-xs text-gray-500">
                All 26 letters are used — this family is full.
              </span>
            )}
          </div>
        </section>
      )}

      {paper && stats && (
        <>
          <section className="card mb-5 p-4 text-sm print:hidden">
            <div className="flex flex-wrap gap-2">
              <span className="badge bg-gray-100 text-gray-800">{stats.total} questions</span>
              <span className="badge bg-gray-100 text-gray-800">
                {paper.total_marks} theory marks
              </span>
              <span className="badge bg-gray-100 text-gray-800">
                {paper.duration_minutes} minutes
              </span>
              <span className="badge bg-emerald-100 text-emerald-800">
                Tier A (UrduMMLU): {stats.tierA}
              </span>
              <span className="badge bg-sky-100 text-sky-800">Authored: {stats.authored}</span>
            </div>
            {paper.contains_tier_a && (
              <p className="mt-3 rounded bg-amber-50 px-3 py-2 text-xs text-amber-900">
                This paper contains UrduMMLU (CC-BY-4.0) content. The attribution footer and the
                “About This Paper” page are added automatically to the PDF and cannot be removed.
              </p>
            )}
          </section>

          {paper.cognitive_report && (
            <section className="card mb-6 p-5 text-sm print:hidden" data-testid="cognitive-report">
              <h2 className="font-semibold text-gray-900">Cognitive split — {paper.cognitive_report.tos}</h2>
              <p className="mt-1 text-xs text-gray-600">
                Mode: <strong>{paper.cognitive_report.mode}</strong>
                {paper.cognitive_report.mode === 'strict'
                  ? ' (board and authored tags only)'
                  : ' (board, authored and inferred tags)'}
              </p>
              {!paper.cognitive_report.applied && (
                <p className="mt-2 rounded bg-gray-50 px-3 py-2 text-xs text-gray-800">
                  {paper.cognitive_report.reason}
                </p>
              )}
              {paper.cognitive_report.applied && (
                <>
                  <table className="mt-3 w-full text-xs">
                    <thead className="text-left text-gray-500">
                      <tr>
                        <th className="pb-1">Section</th>
                        <th className="pb-1">Requested K/U/A</th>
                        <th className="pb-1">Delivered K/U/A</th>
                        <th className="pb-1">Matched</th>
                        <th className="pb-1">Sources</th>
                      </tr>
                    </thead>
                    <tbody>
                      {paper.cognitive_report.sections.map((r) => (
                        <tr key={r.code} className="border-t border-gray-100" data-testid="cognitive-row">
                          <td className="py-1 font-medium">{r.code}</td>
                          <td className="py-1">
                            {r.requested.K}/{r.requested.U}/{r.requested.A}
                          </td>
                          <td className="py-1">
                            {r.delivered.K}/{r.delivered.U}/{r.delivered.A}
                          </td>
                          <td className="py-1">
                            {r.matched} of {r.total}
                          </td>
                          <td className="py-1">
                            {r.sources.board} board · {r.sources.authored} authored · {r.sources.inferred} inferred
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <ul className="mt-3 space-y-1 text-xs text-gray-800">
                    {paper.cognitive_report.sections.map((r) => (
                      <li key={r.code} className={r.fell_back || r.skipped ? 'text-amber-900' : ''}>
                        {r.line}
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {paper.cognitive_disclosure?.lead && (
                <p className="mt-3 rounded bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-900">
                  {paper.cognitive_disclosure.lead}
                </p>
              )}
              {(paper.cognitive_disclosure?.lines ?? []).map((l) => (
                <p key={l} className="mt-2 text-xs text-gray-700">{l}</p>
              ))}
            </section>
          )}

          <article className="card p-6 print:border-0 print:p-0">
            <div className="border-2 border-black p-3 text-center">
              <p className="text-lg font-bold">{paper.school_name}</p>
              <p className="text-xs text-gray-600">{paper.session_label}</p>
              <p className="mt-1 text-base font-bold uppercase">{paper.title_en}</p>
              <div className="mt-2 flex justify-center gap-6 text-sm">
                <span>
                  <strong>Class:</strong> {paper.class_level}
                </span>
                <span>
                  <strong>Time:</strong> {paper.duration_minutes} min
                </span>
                <span>
                  <strong>Marks:</strong> {paper.total_marks}
                </span>
              </div>
            </div>

            {paper.sections.map((s) => (
              <section key={s.code} className="mt-6">
                <div className="border border-black bg-gray-100 px-3 py-2">
                  <div className="flex justify-between text-sm font-bold">
                    <span>
                      SECTION {s.code} — {s.title_en}
                    </span>
                    <span>Marks: {s.section_marks}</span>
                  </div>
                  <p className="text-xs italic text-gray-700">{s.instruction_en}</p>
                </div>
                {s.cognitive_note && (
                  <p className="mt-1 text-xs font-semibold text-amber-900" data-testid="cognitive-section-note">
                    {s.cognitive_note}
                  </p>
                )}

                <ol className="mt-3 space-y-3">
                  {layOutSection(s).map(({ it, label, startsBlock, blk, attempt }) => (
                    <Fragment key={it.code}>
                      {startsBlock && (
                        <li key={`hdr-${blk}`} className="mt-4 list-none">
                          <div className="flex items-baseline justify-between border-b border-dotted border-gray-400 pb-0.5">
                            <span className="text-sm font-bold">{blk}.</span>
                            <span className="text-xs italic text-gray-600">
                              {attempt && attempt < s.items.filter((x) => x.block_label === blk).length
                                ? `Attempt any ${attempt} of ${
                                    s.items.filter((x) => x.block_label === blk).length
                                  } · ${s.marks_per_item} marks each`
                                : `${s.marks_per_item} marks each`}
                            </span>
                          </div>
                        </li>
                      )}
                    <li key={it.code} className="text-sm" dir={isUrdu(it.stem_ur) ? 'rtl' : 'ltr'}>
                      <div className="flex gap-2">
                        <span className="font-semibold">{label}</span>
                        <div className="flex-1">
                          {it.content_removed && (
                            <p className="text-sm italic text-gray-700" data-testid="content-removed">
                              {REMOVED_NOTICE}
                            </p>
                          )}
                          {it.stem_ur && <p className="urdu">{clean(it.stem_ur)}</p>}
                          {it.stem_en && <p className="text-gray-900">{clean(it.stem_en)}</p>}
                          {it.options.length > 0 && (
                            <ul className="mt-1 grid gap-1 sm:grid-cols-2" dir="rtl">
                              {it.options.map((o) => (
                                <li
                                  key={o.label}
                                  className={
                                    showKey && o.is_correct
                                      ? 'font-semibold text-emerald-700'
                                      : 'text-gray-800'
                                  }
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
                          {showKey && it.answer_en && !it.options.length && (
                            <p className="mt-1 rounded bg-emerald-50 px-2 py-1 text-xs text-emerald-900">
                              <strong>Answer:</strong> {clean(it.answer_en)}
                            </p>
                          )}
                        </div>
                        <span className="text-xs text-gray-500">({it.marks})</span>
                      </div>
                    </li>
                    </Fragment>
                  ))}
                </ol>
              </section>
            ))}
          </article>

          <p className="mt-4 text-xs text-gray-500 print:hidden">
            The downloadable <b>PDF</b> additionally contains the OMR bubble sheet, the answer-key
            page, and the “About This Paper — Sources &amp; Licences” page. The <b>DOCX</b> is the
            editable copy for the school office (same attribution, source table and licence link);
            the <b>QTI</b> package imports into Moodle or Canvas with the answer key attached.
          </p>
        </>
      )}
    </main>
  );
}
