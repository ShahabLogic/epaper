'use client';

/**
 * /library — search the PDF library (MEGA-TURN #5, Phase C).
 *
 * Search runs over the OCR text of image-only papers and the text layer of the rest, in Urdu
 * or English. Each hit shows the page number and a snippet. "Open original PDF" opens the
 * scanned PDF itself, never the OCR text: the OCR is only for finding things.
 */
import { useEffect, useState } from 'react';
import { auth } from '@/lib/api';
import { bank, snippetParts, type LibraryHit, type LibrarySearch, type LibraryStats } from '@/lib/bank';
import { isUrdu } from '@/lib/text';

const PAGE_SIZE = 25;

export default function LibraryPage() {
  const [q, setQ] = useState('');
  const [submitted, setSubmitted] = useState('');
  const [classLevel, setClassLevel] = useState('');
  const [subject, setSubject] = useState('');
  const [board, setBoard] = useState('');
  const [year, setYear] = useState('');
  const [docType, setDocType] = useState('');
  const [offset, setOffset] = useState(0);
  const [result, setResult] = useState<LibrarySearch | null>(null);
  const [stats, setStats] = useState<LibraryStats | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!auth.token) {
      window.location.href = '/login';
      return;
    }
    bank.libraryStats().then(setStats).catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!submitted) return;
    setBusy(true);
    setError(null);
    bank
      .librarySearch({
        q: submitted,
        limit: PAGE_SIZE,
        offset,
        ...(classLevel ? { class_level: Number(classLevel) } : {}),
        ...(subject ? { subject } : {}),
        ...(board ? { board } : {}),
        ...(year ? { year: Number(year) } : {}),
        ...(docType ? { doc_type: docType } : {}),
      })
      .then(setResult)
      .catch((e) => setError(e.message))
      .finally(() => setBusy(false));
  }, [submitted, offset, classLevel, subject, board, year, docType]);

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!q.trim()) return;
    setOffset(0);
    setSubmitted(q.trim());
  };

  const pages = result ? Math.max(1, Math.ceil(result.total / PAGE_SIZE)) : 1;
  const pageNo = Math.floor(offset / PAGE_SIZE) + 1;

  return (
    <main className="mx-auto max-w-5xl p-6">
      <h1 className="mb-1 text-2xl font-semibold">PDF library</h1>
      <p className="mb-4 text-sm text-gray-600">
        Search past papers and model papers in Urdu or English. Results link to the original PDF.
        {stats ? (
          <span className="ml-1 text-gray-500">
            {stats.documents} documents indexed
            {stats.excluded_documents ? `, ${stats.excluded_documents} excluded` : ''}.
          </span>
        ) : null}
      </p>

      <form onSubmit={onSubmit} className="card mb-4 p-4">
        <label className="label" htmlFor="lib-q">Search text (Urdu or English)</label>
        <div className="flex gap-2">
          <input
            id="lib-q"
            className="input flex-1"
            value={q}
            dir={isUrdu(q) ? 'rtl' : 'ltr'}
            onChange={(e) => setQ(e.target.value)}
            placeholder="e.g. Ohm's law or اوہم کا قانون"
          />
          <button className="btn-primary" type="submit" disabled={busy}>
            Search
          </button>
        </div>
        <div className="mt-3 grid gap-3 sm:grid-cols-5">
          <div>
            <label className="label" htmlFor="lib-class">Class</label>
            <select id="lib-class" className="input" value={classLevel} onChange={(e) => { setClassLevel(e.target.value); setOffset(0); }}>
              <option value="">Any</option>
              {[9, 10, 11, 12].map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="lib-subject">Subject</label>
            <input id="lib-subject" className="input" value={subject} onChange={(e) => { setSubject(e.target.value); setOffset(0); }} />
          </div>
          <div>
            <label className="label" htmlFor="lib-board">Board</label>
            <input id="lib-board" className="input" value={board} onChange={(e) => { setBoard(e.target.value); setOffset(0); }} />
          </div>
          <div>
            <label className="label" htmlFor="lib-year">Year</label>
            <input id="lib-year" className="input" inputMode="numeric" value={year} onChange={(e) => { setYear(e.target.value.replace(/\D/g, '').slice(0, 4)); setOffset(0); }} />
          </div>
          <div>
            <label className="label" htmlFor="lib-doc">Document type</label>
            <select id="lib-doc" className="input" value={docType} onChange={(e) => { setDocType(e.target.value); setOffset(0); }}>
              <option value="">All</option>
              <option value="past_paper">Past paper</option>
              <option value="model_paper">Model paper</option>
            </select>
          </div>
        </div>
      </form>

      {error ? <p className="mb-3 text-sm text-red-700">{error}</p> : null}
      {!submitted ? (
        <p className="text-sm text-gray-500">Type a word or phrase to search the library.</p>
      ) : busy && !result ? (
        <p className="text-sm text-gray-500">Searching…</p>
      ) : result && result.total === 0 ? (
        <p className="text-sm text-gray-500">No pages match “{result.query}”. Pages whose text could not be read are not searched.</p>
      ) : result ? (
        <>
          <p className="mb-2 text-sm text-gray-600">{result.total.toLocaleString()} matching pages</p>
          <ol className="space-y-3">
            {result.results.map((hit: LibraryHit) => (
              <li key={`${hit.pdf_file_id}-${hit.page_no}`} className="card p-4">
                <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-gray-600">
                  <span className="rounded bg-gray-100 px-1.5 py-0.5 font-medium">
                    {hit.doc_type === 'model_paper' ? 'Model paper' : 'Past paper'}
                  </span>
                  <span>{hit.board}</span>
                  {hit.year ? <span>{hit.year}</span> : null}
                  {hit.session ? <span>{hit.session}</span> : null}
                  {hit.class_level ? <span>Class {hit.class_level}</span> : null}
                  {hit.subject ? <span>{hit.subject}</span> : null}
                  <span className="ml-auto">page {hit.page_no}</span>
                </div>
                <p className="text-sm leading-relaxed" dir="auto">
                  {snippetParts(hit.snippet).map((p, i) =>
                    p.mark ? <mark key={i} className="rounded bg-yellow-200 px-0.5">{p.text}</mark> : <span key={i}>{p.text}</span>,
                  )}
                </p>
                <button
                  type="button"
                  className="mt-2 text-sm text-indigo-700 underline"
                  onClick={() => bank.openLibraryPdf(hit.pdf_file_id, `${hit.board}-${hit.year ?? 'paper'}-p${hit.page_no}.pdf`)}
                >
                  Open original PDF (page {hit.page_no})
                </button>
              </li>
            ))}
          </ol>
          <nav className="mt-4 flex items-center gap-3 text-sm">
            <button className="btn-primary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
              Previous
            </button>
            <span>Page {pageNo} of {pages}</span>
            <button className="btn-primary" disabled={pageNo >= pages} onClick={() => setOffset(offset + PAGE_SIZE)}>
              Next
            </button>
          </nav>
        </>
      ) : null}
    </main>
  );
}
