'use client';

/**
 * /question-bank/import — upload a CSV/XLSX bank, map its columns, check every row,
 * then confirm. Nothing reaches the database until "Confirm import" is pressed.
 *
 * The mapping step is deliberately explicit (exameow-style): we suggest a mapping from
 * the header row, the teacher can change any field, and pressing "Check rows again"
 * re-runs validation on the server without re-uploading anything.
 */
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { api, auth, downloadAuthed } from '@/lib/api';
import Nav from '@/components/nav';
import type { ImportPreview } from '@/lib/types';

const NOT_MAPPED = '';

export default function ImportPage() {
  const [ready, setReady] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<{ imported: number; codes: string[] } | null>(null);

  useEffect(() => {
    if (!auth.token) {
      window.location.href = '/login';
      return;
    }
    setReady(true);
  }, []);

  const runPreview = useCallback(
    async (f: File, m?: Record<string, string>) => {
      setBusy(true);
      setError(null);
      setDone(null);
      try {
        const p = await api.importPreview(f, m);
        setPreview(p);
        setMapping(p.mapping);
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Could not read that file');
      } finally {
        setBusy(false);
      }
    },
    [],
  );

  async function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0] ?? null;
    setFile(f);
    setPreview(null);
    setDone(null);
    if (f) await runPreview(f);
  }

  async function onConfirm() {
    if (!file || !preview) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api.importCommit(file, mapping);
      setDone({ imported: result.imported, codes: result.codes });
      setPreview(null);
      setFile(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The import failed');
    } finally {
      setBusy(false);
    }
  }

  if (!ready) return null;

  const invalidCount = preview?.summary.invalid ?? 0;
  const unmapped = preview?.summary.unmapped_required_fields ?? [];
  const canImport = !!preview && preview.summary.can_import && unmapped.length === 0;

  return (
    <main className="mx-auto max-w-6xl px-5 py-8">
      <Nav title="Import your question bank" subtitle="CSV or Excel · nothing is saved until you confirm" />

      <section className="card mb-5">
        <div className="flex flex-wrap items-center gap-3">
          <button
            className="btn-primary"
            onClick={() =>
              void downloadAuthed(api.templateUrl, 'paperdesk-question-template.csv').catch((e) =>
                setError(e instanceof Error ? e.message : 'Download failed'),
              )
            }
          >
            Download the CSV template
          </button>
          <span className="text-sm text-gray-600">
            One example row per item type — replace them with your own questions.
          </span>
        </div>
        <div className="mt-4">
          <label className="block text-sm font-medium text-gray-700" htmlFor="file">
            Choose a .csv or .xlsx file
          </label>
          <input
            id="file"
            type="file"
            accept=".csv,.xlsx,.xlsm,.tsv,.txt"
            onChange={onFile}
            className="mt-1 block w-full text-sm file:mr-3 file:rounded file:border-0 file:bg-gray-900 file:px-3 file:py-2 file:text-white"
          />
        </div>
        {busy && <p className="mt-3 text-sm text-gray-500">Checking every row…</p>}
        {error && (
          <p className="mt-3 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">
            {error}
          </p>
        )}
        {done && (
          <div className="mt-3 rounded border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900">
            <p className="font-semibold">
              Imported {done.imported} question{done.imported === 1 ? '' : 's'}.
            </p>
            <p className="mt-1">
              They now wear the <strong>Teacher-imported · this school</strong> badge and are
              usable in the generator.{' '}
              <Link className="underline" href="/question-bank">
                Open the question bank
              </Link>
            </p>
            <p className="mt-1 font-mono text-[11px] text-emerald-800">
              {done.codes.slice(0, 8).join(', ')}
              {done.codes.length > 8 ? ' …' : ''}
            </p>
          </div>
        )}
      </section>

      {preview && (
        <>
          {/* ------------------------------------------------ column mapping */}
          <section className="card mb-5">
            <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-lg font-semibold text-gray-900">1 · Map the columns</h2>
              <span className="text-xs text-gray-500">
                {preview.filename} · {preview.columns.length} columns detected
              </span>
            </div>
            <p className="mb-3 text-sm text-gray-600">
              We guessed this mapping from your header row. Change anything that is wrong —
              nothing is imported on a guess.
            </p>
            <div className="grid gap-3 md:grid-cols-2">
              {preview.fields.map((f) => (
                <label key={f.key} className="block">
                  <span className="text-[13px] font-medium text-gray-800">
                    {f.label}
                    {f.required && <span className="ml-1 text-red-600">*</span>}
                  </span>
                  <select
                    className="mt-1 w-full rounded border border-gray-300 px-2 py-1.5 text-sm"
                    value={mapping[f.key] ?? NOT_MAPPED}
                    onChange={(e) => setMapping({ ...mapping, [f.key]: e.target.value })}
                  >
                    <option value={NOT_MAPPED}>— not mapped —</option>
                    {preview.columns.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                  <span className="text-[11px] text-gray-500">{f.help}</span>
                </label>
              ))}
            </div>
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <button
                className="btn-ghost"
                disabled={!file || busy}
                onClick={() => file && runPreview(file, mapping)}
              >
                Check rows again
              </button>
              {preview.summary.unknown_fields.length > 0 && (
                <span className="text-xs text-gray-500">
                  Ignored fields: {preview.summary.unknown_fields.join(', ')}
                </span>
              )}
            </div>
          </section>

          {/* ------------------------------------------------ row preview */}
          <section className="card mb-5">
            <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-lg font-semibold text-gray-900">2 · Check every row</h2>
              <span className="text-xs text-gray-500">
                {preview.summary.total} rows · {preview.summary.valid} ready ·{' '}
                <strong className={invalidCount ? 'text-red-700' : ''}>
                  {invalidCount} with errors
                </strong>{' '}
                · {preview.summary.warnings} with warnings
              </span>
            </div>

            {unmapped.length > 0 && (
              <p className="mb-3 rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                These required fields are still unmapped:{' '}
                <strong>{unmapped.join(', ')}</strong>
              </p>
            )}
            {invalidCount > 0 && (
              <p className="mb-3 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">
                {invalidCount} row{invalidCount === 1 ? '' : 's'} cannot be imported. Fix them in
                your spreadsheet and upload the file again — nothing has been saved.
              </p>
            )}

            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b text-left text-xs uppercase tracking-wide text-gray-500">
                    <th className="py-2 pr-3">Row</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 pr-3">Question</th>
                    <th className="py-2 pr-3">Type</th>
                    <th className="py-2 pr-3">Ch</th>
                    <th className="py-2 pr-3">Marks</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.rows.map((r) => (
                    <tr
                      key={r.row_no}
                      className={`border-b align-top ${r.ok ? '' : 'bg-red-50'}`}
                    >
                      <td className="py-2 pr-3 font-mono text-xs text-gray-500">{r.row_no}</td>
                      <td className="py-2 pr-3">
                        {r.ok ? (
                          r.warnings.length ? (
                            <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[11px] text-amber-900">
                              warning
                            </span>
                          ) : (
                            <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-[11px] text-emerald-800">
                              ready
                            </span>
                          )
                        ) : (
                          <span className="rounded bg-red-100 px-1.5 py-0.5 text-[11px] text-red-800">
                            error
                          </span>
                        )}
                      </td>
                      <td className="max-w-md py-2 pr-3">
                        <p className={r.ok ? 'text-gray-800' : 'text-gray-700'}>
                          {r.values.question_text || <em className="text-gray-400">empty</em>}
                        </p>
                        {r.values.question_text && /[\u0600-\u06ff]/.test(r.values.question_text) && (
                          <p dir="rtl" className="text-gray-800" style={{ fontFamily: 'Noto Nastaliq Urdu, serif' }}>
                            {r.values.question_text}
                          </p>
                        )}
                        {r.errors.map((e) => (
                          <p key={e} className="mt-1 text-[12px] font-medium text-red-700">
                            ✗ {e}
                          </p>
                        ))}
                        {r.warnings.map((w) => (
                          <p key={w} className="mt-1 text-[12px] text-amber-700">
                            ! {w}
                          </p>
                        ))}
                      </td>
                      <td className="py-2 pr-3 text-gray-600">{r.values.item_type ?? '—'}</td>
                      <td className="py-2 pr-3 text-gray-600">{r.values.chapter ?? '—'}</td>
                      <td className="py-2 pr-3 text-gray-600">{r.values.marks ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {/* ------------------------------------------------ confirm */}
          <section className="card">
            <h2 className="text-lg font-semibold text-gray-900">3 · Confirm the import</h2>
            <p className="mt-1 text-sm text-gray-600">
              {canImport
                ? `${preview.summary.valid} question${
                    preview.summary.valid === 1 ? '' : 's'
                  } will be added to your school's bank. They stay private to your school and wear the "Teacher-imported" badge.`
                : 'Fix the problems above and re-upload your file. Nothing is saved in the meantime.'}
            </p>
            <div className="mt-3 flex items-center gap-3">
              <button className="btn-primary" disabled={!canImport || busy} onClick={onConfirm}>
                Confirm import
              </button>
              <Link className="btn-ghost" href="/question-bank">
                Cancel
              </Link>
            </div>
          </section>
        </>
      )}
    </main>
  );
}
