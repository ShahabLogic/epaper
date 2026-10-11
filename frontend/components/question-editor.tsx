'use client';

/**
 * QuestionEditor — create, edit or duplicate a question, with Bloom and SLO tagging.
 *
 * Two rules are visible in the UI, because they are the rules the server enforces:
 *   * a question from the shared bank is read-only here — the button says "Duplicate
 *     into my school" instead of "Save", and the copy keeps the original's badge;
 *   * provenance (licence, source, attribution) is shown, never editable. It is set by
 *     the path the question arrived through, not by whoever edits it later.
 */
import { useEffect, useMemo, useState } from 'react';
import { api } from '@/lib/api';
import ProvenanceBadge from '@/components/badge';
import type { Question, QuestionInput, SLO } from '@/lib/types';
import { BLOOM_LABELS } from '@/lib/types';

const CHAPTERS: Record<number, string> = {
  1: 'Physical Quantities and Measurements',
  2: 'Kinematics',
  3: 'Dynamics',
  4: 'Turning Effect of Forces',
  5: 'Gravitation',
  6: 'Work and Energy',
  7: 'Properties of Matter',
  8: 'Thermal Properties of Matter',
  9: 'Transfer of Heat',
};

type Mode = 'create' | 'edit' | 'duplicate';

const BLANK: QuestionInput = {
  class_level: 9,
  subject: 'Physics',
  chapter_no: 1,
  item_type: 'mcq',
  difficulty: 'medium',
  bloom_level: 1,
  marks: 1,
  stem_en: '',
  stem_ur: '',
  answer_en: '',
  options: [
    { label: 'A', text: '', is_correct: false },
    { label: 'B', text: '', is_correct: false },
    { label: 'C', text: '', is_correct: false },
    { label: 'D', text: '', is_correct: false },
  ],
  slo_ids: [],
  tags: [],
};

export default function QuestionEditor({
  mode,
  question,
  onClose,
  onSaved,
}: {
  mode: Mode;
  question?: Question | null;
  onClose: () => void;
  onSaved: (message: string) => void;
}) {
  const [form, setForm] = useState<QuestionInput>(BLANK);
  const [slos, setSlos] = useState<SLO[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.slos(9, 'Physics').then(setSlos).catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!question) {
      setForm(BLANK);
      return;
    }
    setForm({
      class_level: question.class_level,
      subject: question.subject,
      chapter_no: question.chapter_no,
      item_type: question.item_type,
      difficulty: question.difficulty as QuestionInput['difficulty'],
      bloom_level: question.bloom_level,
      marks: question.marks,
      stem_en: question.stem_en ?? '',
      stem_ur: question.stem_ur ?? '',
      answer_en: question.answer_en ?? '',
      answer_ur: null,
      options:
        question.options.length > 0
          ? question.options.map((o) => ({ label: o.label, text: o.text, is_correct: o.is_correct }))
          : BLANK.options,
      slo_ids: question.slo_ids,
      tags: question.tags ?? [],
      board: question.board,
      year: question.year,
      session: question.session,
    });
  }, [question]);

  const chapterSlos = useMemo(
    () => slos.filter((s) => s.chapter_no === form.chapter_no),
    [slos, form.chapter_no],
  );

  // ---------- local validation mirrors the server's, so errors show before a round trip
  const problems: string[] = [];
  if (!(form.stem_en || form.stem_ur)?.trim()) problems.push('The question needs text.');
  if (form.item_type === 'mcq') {
    const filled = (form.options ?? []).filter((o) => o.text.trim());
    if (filled.length < 2) problems.push('An MCQ needs at least two options.');
    if (filled.filter((o) => o.is_correct).length !== 1)
      problems.push('Exactly one option must be marked correct.');
  }

  const readOnly = mode === 'edit' && question ? !question.editable : false;

  async function save() {
    setBusy(true);
    setError(null);
    try {
      if (mode === 'create') {
        const created = await api.createQuestion(form);
        onSaved(`Added ${created.code} to ${'your school'}'s bank.`);
      } else if (mode === 'duplicate' && question) {
        const copy = await api.duplicateQuestion(question.id);
        onSaved(`Duplicated into your school as ${copy.code} — it keeps the original licence.`);
      } else if (question) {
        const updated = await api.updateQuestion(question.id, form);
        onSaved(`Saved changes to ${updated.code}.`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save');
    } finally {
      setBusy(false);
    }
  }

  const title =
    mode === 'create' ? 'New question' : mode === 'duplicate' ? 'Duplicate into my school' : `Edit ${question?.code}`;

  return (
    <div className="fixed inset-0 z-40 flex items-start justify-center overflow-y-auto bg-black/40 p-4">
      <div className="w-full max-w-3xl rounded-lg bg-white p-5 shadow-xl">
        <div className="mb-3 flex items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-gray-900">{title}</h2>
            {question && (
              <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-gray-500">
                <ProvenanceBadge badge={question.badge} small />
                {question.school_id === null ? (
                  <span>shared bank · read-only</span>
                ) : (
                  <span>your school · editable</span>
                )}
              </div>
            )}
          </div>
          <button className="btn-ghost" onClick={onClose}>
            Close
          </button>
        </div>

        {mode === 'edit' && question && !question.editable && (
          <p className="mb-3 rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            This question is in the shared bank, so it cannot be edited here. Duplicate it
            into your school — the copy keeps its licence and attribution — and edit that.
          </p>
        )}

        <div className="grid gap-3 sm:grid-cols-2">
          <label className="sm:col-span-2">
            <span className="label">Question text (English)</span>
            <textarea
              className="input"
              rows={2}
              value={form.stem_en ?? ''}
              onChange={(e) => setForm({ ...form, stem_en: e.target.value })}
            />
          </label>
          <label className="sm:col-span-2">
            <span className="label">Question text (Urdu) — optional</span>
            <textarea
              className="input urdu"
              dir="rtl"
              rows={2}
              value={form.stem_ur ?? ''}
              onChange={(e) => setForm({ ...form, stem_ur: e.target.value })}
            />
          </label>

          <label>
            <span className="label">Item type</span>
            <select
              className="input"
              value={form.item_type}
              onChange={(e) =>
                setForm({ ...form, item_type: e.target.value as QuestionInput['item_type'] })
              }
            >
              <option value="mcq">MCQ</option>
              <option value="short">Short answer</option>
              <option value="long">Long answer</option>
            </select>
          </label>
          <label>
            <span className="label">Marks</span>
            <input
              type="number"
              min={1}
              max={50}
              className="input"
              value={form.marks}
              onChange={(e) => setForm({ ...form, marks: Number(e.target.value) })}
            />
          </label>

          <label>
            <span className="label">Chapter</span>
            <select
              className="input"
              value={form.chapter_no}
              onChange={(e) => setForm({ ...form, chapter_no: Number(e.target.value), slo_ids: [] })}
            >
              {Object.entries(CHAPTERS).map(([n, name]) => (
                <option key={n} value={n}>
                  Ch {n} — {name}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span className="label">Difficulty</span>
            <select
              className="input"
              value={form.difficulty}
              onChange={(e) =>
                setForm({ ...form, difficulty: e.target.value as QuestionInput['difficulty'] })
              }
            >
              <option value="easy">Easy</option>
              <option value="medium">Medium</option>
              <option value="hard">Hard</option>
            </select>
          </label>

          <label>
            <span className="label">Bloom level</span>
            <select
              className="input"
              value={form.bloom_level}
              onChange={(e) => setForm({ ...form, bloom_level: Number(e.target.value) })}
            >
              {Object.entries(BLOOM_LABELS).map(([n, label]) => (
                <option key={n} value={n}>
                  {n} · {label}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span className="label">Tags (comma separated)</span>
            <input
              className="input"
              value={(form.tags ?? []).join(', ')}
              onChange={(e) =>
                setForm({
                  ...form,
                  tags: e.target.value.split(',').map((t) => t.trim()).filter(Boolean),
                })
              }
            />
          </label>
        </div>

        {form.item_type === 'mcq' && (
          <fieldset className="mt-4">
            <legend className="label">Options — tick the correct one</legend>
            <div className="space-y-2">
              {(form.options ?? []).map((o, i) => (
                <div key={i} className="flex items-center gap-2">
                  <span className="w-5 text-sm font-semibold text-gray-500">{o.label}</span>
                  <input
                    type="radio"
                    name="correct"
                    checked={o.is_correct}
                    onChange={() =>
                      setForm({
                        ...form,
                        options: (form.options ?? []).map((x, j) => ({ ...x, is_correct: j === i })),
                      })
                    }
                  />
                  <input
                    className="input"
                    value={o.text}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        options: (form.options ?? []).map((x, j) =>
                          j === i ? { ...x, text: e.target.value } : x,
                        ),
                      })
                    }
                  />
                </div>
              ))}
            </div>
          </fieldset>
        )}

        {form.item_type !== 'mcq' && (
          <label className="mt-3 block">
            <span className="label">Model answer</span>
            <textarea
              className="input"
              rows={2}
              value={form.answer_en ?? ''}
              onChange={(e) => setForm({ ...form, answer_en: e.target.value })}
            />
          </label>
        )}

        <div className="mt-4">
          <p className="label">SLOs — chapter {form.chapter_no}</p>
          {chapterSlos.length === 0 ? (
            <p className="text-xs text-gray-500">No SLOs recorded for this chapter.</p>
          ) : (
            <div className="space-y-1">
              {chapterSlos.map((s) => (
                <label key={s.id} className="flex items-start gap-2 text-sm">
                  <input
                    type="checkbox"
                    className="mt-0.5"
                    checked={(form.slo_ids ?? []).includes(s.id)}
                    onChange={(e) => {
                      const current = form.slo_ids ?? [];
                      setForm({
                        ...form,
                        slo_ids: e.target.checked
                          ? [...current, s.id]
                          : current.filter((id) => id !== s.id),
                      });
                    }}
                  />
                  <span>
                    <span className="font-mono text-xs text-gray-500">{s.code}</span>{' '}
                    {s.text_en}{' '}
                    <span className="text-[11px] text-gray-500">({s.cognitive_level})</span>
                  </span>
                </label>
              ))}
            </div>
          )}
        </div>

        {readOnly && (
          <p className="mt-3 text-xs text-gray-500">
            Read-only: shared-bank rows can only be duplicated.
          </p>
        )}
        {problems.length > 0 && !readOnly && (
          <ul className="mt-3 list-disc pl-5 text-sm text-amber-800">
            {problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        )}
        {error && (
          <p className="mt-3 rounded border border-red-200 bg-red-50 p-2 text-sm text-red-800">
            {error}
          </p>
        )}

        <div className="mt-4 flex items-center gap-2">
          {mode === 'edit' && question && !question.editable ? (
            <button className="btn-primary" disabled={busy} onClick={() => void save()}>
              Duplicate into my school
            </button>
          ) : (
            <button
              className="btn-primary"
              disabled={busy || problems.length > 0}
              onClick={() => void save()}
            >
              {mode === 'create' ? 'Create question' : 'Save changes'}
            </button>
          )}
          <button className="btn-ghost" onClick={onClose}>
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
}
