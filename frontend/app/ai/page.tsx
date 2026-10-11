'use client';

import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import Nav from '@/components/nav';
import { api, auth } from '@/lib/api';
import type { AIDraft, AIGenerateResult, AIGeneration, AIProvider } from '@/lib/types';

const CHAPTER_TITLES: Record<number, string> = {
  1: 'Physical Quantities & Measurement',
  2: 'Kinematics',
  3: 'Dynamics',
  4: 'Turning Effect of Forces',
  5: 'Forces and Matter',
  6: 'Work and Energy',
  7: 'Properties of Matter',
  8: 'Waves and Sound',
  9: 'Heat and Thermodynamics',
};

const SAMPLE_PASSAGE =
  "Newton's second law of motion states that the acceleration of an object is directly " +
  'proportional to the net force acting on it and inversely proportional to its mass. The ' +
  'relationship is written as force equals mass times acceleration, and the SI unit of force ' +
  'is the newton. A body of mass two kilograms accelerating at three metres per second squared ' +
  'experiences a net force of six newtons. Momentum is defined as the product of mass and ' +
  'velocity, and it is a vector quantity measured in kilogram metres per second. The law of ' +
  'conservation of momentum states that the total momentum of an isolated system remains ' +
  'constant provided no external force acts upon it. Friction is a force that opposes the ' +
  'relative motion of two surfaces in contact.';

export default function AIPage() {
  const [ready, setReady] = useState(false);
  const [provider, setProvider] = useState<{
    provider: AIProvider;
    judge: AIProvider;
    dedupe_threshold: number;
  } | null>(null);

  const [classLevel, setClassLevel] = useState(9);
  const [subject, setSubject] = useState('Physics');
  const [chapterNo, setChapterNo] = useState(3);
  const [itemType, setItemType] = useState('mcq');
  const [count, setCount] = useState(5);
  const [topic, setTopic] = useState('');
  const [sourceKind, setSourceKind] = useState<'text' | 'pdf'>('text');
  const [sourceText, setSourceText] = useState('');
  const [file, setFile] = useState<File | null>(null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AIGenerateResult | null>(null);

  const [drafts, setDrafts] = useState<AIDraft[]>([]);
  const [generations, setGenerations] = useState<AIGeneration[]>([]);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [d, g] = await Promise.all([api.aiDrafts(), api.aiGenerations()]);
      setDrafts(d);
      setGenerations(g);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    if (!auth.token) {
      window.location.href = '/login';
      return;
    }
    setReady(true);
    api
      .aiProviders()
      .then(setProvider)
      .catch((e) => setError(e.message));
    load();
  }, [load]);

  const onGenerate = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    setResult(null);
    try {
      const out =
        sourceKind === 'pdf'
          ? await api.aiGenerateFromPdf(
              (() => {
                const fd = new FormData();
                if (file) fd.append('file', file);
                fd.append('class_level', String(classLevel));
                fd.append('subject', subject);
                fd.append('chapter_no', String(chapterNo));
                fd.append('item_type', itemType);
                fd.append('count', String(count));
                fd.append('topic', topic);
                return fd;
              })(),
            )
          : await api.aiGenerate({
              class_level: classLevel,
              subject,
              chapter_no: chapterNo,
              item_type: itemType,
              count,
              topic,
              source_kind: 'text',
              source_text: sourceText,
            });
      setResult(out);
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const approve = async (id: number) => {
    try {
      await api.aiApprove(id);
      setNotice('Approved — the question is now in your bank and can be drawn onto papers.');
      setDrafts((d) => d.filter((row) => row.question.id !== id));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const reject = async (id: number) => {
    try {
      await api.aiReject(id);
      setNotice('Discarded.');
      setDrafts((d) => d.filter((row) => row.question.id !== id));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  if (!ready) return null;

  return (
    <main className="mx-auto max-w-6xl p-6">
      <Nav
        title="AI question drafts"
        subtitle="Generate from your own chapter text, then approve what survives review"
      />

      {/* ---- the honesty banner: which provider is actually answering ---- */}
      {provider && (
        <section
          data-testid="provider-banner"
          className={`card mb-5 p-4 text-sm ${
            provider.provider.is_real_model
              ? 'border-gray-200'
              : 'border-amber-300 bg-amber-50'
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold text-gray-900">
              {provider.provider.is_real_model
                ? `Generating with ${provider.provider.provider} · ${provider.provider.model}`
                : 'No language model configured — running the offline deterministic provider'}
            </h2>
            <span className="text-xs text-gray-600">
              checked by <code>{provider.judge.model}</code>
            </span>
          </div>
          <p className="mt-2 text-xs text-gray-700">{provider.provider.note}</p>
          {!provider.provider.is_real_model && (
            <p className="mt-2 text-xs text-amber-900">
              To use a real model, set <code>AI_PROVIDER=openai</code> with{' '}
              <code>AI_BASE_URL</code> and an API key in the environment. Nothing else in the
              app changes — the pipeline, the judge and this screen are identical either way.
            </p>
          )}
        </section>
      )}

      {/* ---- the request form ---- */}
      <section className="card mb-5 p-5">
        <h2 className="mb-3 font-semibold text-gray-900">Generate from your own material</h2>
        <p className="mb-4 text-xs text-gray-600">
          The model is given the passage below and nothing else. It cannot see your textbook,
          the internet, or anything you have not pasted — which is what keeps a generated
          question answerable from the material your class actually has.
        </p>

        <div className="mb-3 flex flex-wrap gap-2">
          {(['text', 'pdf'] as const).map((kind) => (
            <button
              key={kind}
              onClick={() => setSourceKind(kind)}
              className={sourceKind === kind ? 'btn-primary' : 'btn-ghost'}
            >
              {kind === 'text' ? 'Paste chapter text' : 'Upload a PDF'}
            </button>
          ))}
        </div>

        {sourceKind === 'text' ? (
          <div>
            <textarea
              data-testid="source-text"
              className="w-full rounded-md border border-gray-300 p-3 font-mono text-xs"
              rows={8}
              placeholder="Paste the section of the chapter you want questions on…"
              value={sourceText}
              onChange={(e) => setSourceText(e.target.value)}
            />
            <button
              className="mt-2 text-xs text-blue-700 underline"
              onClick={() => setSourceText(SAMPLE_PASSAGE)}
            >
              use the sample passage (Newton’s second law)
            </button>
          </div>
        ) : (
          <div>
            <input
              data-testid="source-file"
              type="file"
              accept=".pdf"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              className="text-sm"
            />
            <p className="mt-2 text-xs text-gray-600">
              Text is extracted in memory and not stored. A scanned or image-only PDF will be
              refused rather than guessed at.
            </p>
          </div>
        )}

        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-5">
          <label className="text-xs">
            Class
            <input
              type="number"
              className="mt-1 w-full rounded border border-gray-300 p-1.5"
              value={classLevel}
              onChange={(e) => setClassLevel(Number(e.target.value))}
            />
          </label>
          <label className="text-xs">
            Subject
            <input
              className="mt-1 w-full rounded border border-gray-300 p-1.5"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
            />
          </label>
          <label className="text-xs">
            Chapter
            <select
              className="mt-1 w-full rounded border border-gray-300 p-1.5"
              value={chapterNo}
              onChange={(e) => setChapterNo(Number(e.target.value))}
            >
              {Object.entries(CHAPTER_TITLES).map(([n, title]) => (
                <option key={n} value={n}>
                  {n} — {title}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs">
            Type
            <select
              className="mt-1 w-full rounded border border-gray-300 p-1.5"
              value={itemType}
              onChange={(e) => setItemType(e.target.value)}
            >
              <option value="mcq">MCQ</option>
              <option value="short">Short</option>
              <option value="long">Long</option>
            </select>
          </label>
          <label className="text-xs">
            How many
            <input
              type="number"
              min={1}
              max={20}
              className="mt-1 w-full rounded border border-gray-300 p-1.5"
              value={count}
              onChange={(e) => setCount(Number(e.target.value))}
            />
          </label>
        </div>

        <label className="mt-3 block text-xs">
          Topic (optional) — focuses retrieval on the part of the passage you care about
          <input
            className="mt-1 w-full rounded border border-gray-300 p-1.5"
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            placeholder="e.g. momentum"
          />
        </label>

        <button
          data-testid="generate-btn"
          className="btn-primary mt-4"
          disabled={busy || (sourceKind === 'text' ? !sourceText.trim() : !file)}
          onClick={onGenerate}
        >
          {busy ? 'Generating…' : 'Generate drafts →'}
        </button>
      </section>

      {notice && (
        <div
          data-testid="notice"
          className="mb-4 rounded-md border border-green-300 bg-green-50 px-3 py-2 text-sm text-green-900"
        >
          {notice}
        </div>
      )}
      {error && (
        <div
          data-testid="error"
          className="mb-4 rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900"
        >
          {error}
        </div>
      )}

      {/* ---- the run report ---- */}
      {result && (
        <section data-testid="run-report" className="card mb-5 p-5 text-sm">
          <h2 className="mb-2 font-semibold text-gray-900">What that run did</h2>
          <p className="mb-3 text-xs text-gray-700">
            Requested <strong>{result.generation.requested_count}</strong> · produced{' '}
            <strong>{result.generation.produced_count}</strong> · kept{' '}
            <strong>{result.generation.kept_count}</strong> · rejected{' '}
            <strong>{result.generation.rejected_count}</strong>
          </p>

          {result.generation.rejected.length > 0 && (
            <div className="mb-3 rounded-md border border-amber-300 bg-amber-50 p-3">
              <p className="mb-2 font-medium text-amber-900">
                {result.generation.rejected.length} item(s) were rejected — and why
              </p>
              {result.generation.rejected.map((r, i) => (
                <div key={i} className="mb-2 text-xs text-amber-900">
                  <div className="italic">“{r.stem}”</div>
                  {r.reasons.map((reason, j) => (
                    <div key={j}>↳ {reason}</div>
                  ))}
                </div>
              ))}
            </div>
          )}

          <details className="text-xs text-gray-600">
            <summary className="cursor-pointer">the passage the model was given</summary>
            <p className="mt-2 whitespace-pre-wrap rounded bg-gray-50 p-3 font-mono">
              {result.passage}
            </p>
          </details>
        </section>
      )}

      {/* ---- the approval queue ---- */}
      <section data-testid="drafts" className="card mb-5 p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-semibold text-gray-900">
            Awaiting your approval ({drafts.length})
          </h2>
          {drafts.length > 1 && (
            <button
              className="btn-ghost text-xs"
              onClick={async () => {
                await Promise.all(drafts.map((d) => api.aiApprove(d.question.id)));
                setNotice(`Approved ${drafts.length} questions.`);
                setDrafts([]);
              }}
            >
              Approve all {drafts.length}
            </button>
          )}
        </div>

        {drafts.length === 0 ? (
          <p className="text-sm text-gray-600">
            Nothing waiting. Drafts you generate appear here, and{' '}
            <strong>only here</strong> — they are not in your question bank and cannot be
            drawn onto a paper until you approve them.
          </p>
        ) : (
          <div className="divide-y divide-gray-100">
            {drafts.map(({ question: q, verdict, verdict_notes, grounding, similarity }) => (
              <div key={q.id} data-testid="draft-row" className="py-4">
                <div className="mb-2 flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs text-gray-700">{q.code}</span>
                  <span className="badge bg-purple-100 text-purple-900">
                    AI-generated · unverified
                  </span>
                  <span className="text-xs text-gray-500">
                    Ch {q.chapter_no} · {q.item_type.toUpperCase()} · Bloom {q.bloom_level}
                  </span>
                  {similarity !== null && similarity !== undefined && (
                    <span
                      className={`text-xs ${
                        similarity > 0.4 ? 'text-amber-700' : 'text-gray-500'
                      }`}
                    >
                      nearest existing question: {(similarity * 100).toFixed(0)}% similar
                    </span>
                  )}
                </div>

                <p className="mb-2 text-sm text-gray-900">{q.stem_en}</p>

                {q.options.length > 0 && (
                  <ul className="mb-2 space-y-1 text-xs">
                    {q.options.map((o) => (
                      <li
                        key={o.label}
                        className={
                          o.is_correct ? 'font-semibold text-green-800' : 'text-gray-700'
                        }
                      >
                        {o.is_correct ? '✓' : '○'} {o.label}. {o.text}
                      </li>
                    ))}
                  </ul>
                )}

                {verdict_notes && (
                  <p className="mb-2 rounded bg-gray-50 px-2 py-1.5 text-xs text-gray-700">
                    <strong>Judge:</strong> {verdict_notes}
                  </p>
                )}

                {grounding && (
                  <details className="mb-2 text-xs text-gray-600">
                    <summary className="cursor-pointer">
                      the sentence in your text this came from
                    </summary>
                    <p className="mt-1 rounded bg-gray-50 p-2 italic">“{grounding}”</p>
                  </details>
                )}

                <div className="flex gap-2">
                  <button className="btn-primary text-xs" onClick={() => approve(q.id)}>
                    ✓ Approve — add to my bank
                  </button>
                  <button className="btn-ghost text-xs" onClick={() => reject(q.id)}>
                    ✕ Discard
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* ---- history ---- */}
      {generations.length > 0 && (
        <section className="card p-5 text-sm">
          <h2 className="mb-3 font-semibold text-gray-900">Generation history</h2>
          <div className="divide-y divide-gray-100 text-xs">
            {generations.slice(0, 10).map((g) => (
              <div key={g.id} className="flex flex-wrap justify-between gap-2 py-2">
                <span className="text-gray-700">
                  <span className="font-mono">{g.provider}</span> · {g.item_type.toUpperCase()} ×{' '}
                  {g.requested_count} requested
                </span>
                <span className="text-gray-500">
                  kept {g.kept_count}, rejected {g.rejected_count}
                  {g.status === 'failed' && ' · FAILED'}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      <p className="mt-6 text-xs text-gray-500">
        Every approved item keeps its{' '}
        <span className="badge bg-purple-100 text-purple-900">AI-generated</span> badge for
        life, in the bank and on any paper it is printed on. Approving means you read it and
        stand behind it — not that it became a board question. See{' '}
        <Link href="/licenses" className="underline">
          /licenses
        </Link>
        .
      </p>
    </main>
  );
}
