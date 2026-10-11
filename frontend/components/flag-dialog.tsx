'use client';

/**
 * FlagDialog — report a problem with a question.
 *
 * The dialog says what actually happens: the question is held out of new papers for
 * this school until a reviewer closes the flag. A form that quietly wrote a row
 * somewhere would not be worth the teacher's time.
 */
import { useState } from 'react';
import { api } from '@/lib/api';
import { clean, isUrdu } from '@/lib/text';
import type { FlagReason, Question } from '@/lib/types';

const REASONS: { value: FlagReason; label: string }[] = [
  { value: 'wrong_answer', label: 'The answer or key is wrong' },
  { value: 'typo', label: 'Typo or printing mistake' },
  { value: 'off_syllabus', label: 'Off the syllabus for this class' },
  { value: 'duplicate', label: 'Duplicate of another question' },
  { value: 'unclear', label: 'The wording is unclear' },
  { value: 'inappropriate', label: 'Inappropriate content' },
  { value: 'out_of_date', label: 'Out of date with the current scheme' },
  { value: 'other', label: 'Something else' },
];

export default function FlagDialog({
  question,
  onClose,
  onFlagged,
}: {
  question: Question;
  onClose: () => void;
  onFlagged: (message: string) => void;
}) {
  const [reason, setReason] = useState<FlagReason>('wrong_answer');
  const [comment, setComment] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await api.flagQuestion(question.id, { reason, comment: comment.trim() || undefined });
      onFlagged(
        `${question.code} was reported. It is held out of new papers for this school until a reviewer closes the flag.`,
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not send the report');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/40 p-4">
      <div className="w-full max-w-lg rounded-lg bg-white p-5 shadow-xl">
        <h2 className="text-lg font-semibold text-gray-900">Report a problem</h2>
        <p className="mt-1 text-sm text-gray-600">
          <span className="font-mono text-xs">{question.code}</span>{' '}
          {question.stem_en
            ? clean(question.stem_en)
            : isUrdu(question.stem_ur) && (
                <span className="urdu inline-block">{clean(question.stem_ur)}</span>
              )}
          {!question.stem_en && !isUrdu(question.stem_ur) && clean(question.stem_ur)}
        </p>

        <label className="mt-4 block">
          <span className="label">What is wrong?</span>
          <select
            className="input"
            value={reason}
            onChange={(e) => setReason(e.target.value as FlagReason)}
          >
            {REASONS.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </select>
        </label>

        <label className="mt-3 block">
          <span className="label">Anything the reviewer should know? (optional)</span>
          <textarea
            className="input"
            rows={3}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
          />
        </label>

        <p className="mt-3 rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">
          While this flag is open the question will not be drawn onto new papers for your
          school. Your reviewer sees it in the review queue with this note.
        </p>

        {error && <p className="mt-3 text-sm text-red-700">{error}</p>}

        <div className="mt-4 flex gap-2">
          <button className="btn-primary" disabled={busy} onClick={() => void submit()}>
            Send report
          </button>
          <button className="btn-ghost" onClick={onClose}>
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
}
