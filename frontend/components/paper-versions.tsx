'use client';

/**
 * PaperVersions — the editable details of one paper, and its version history (Slice 7).
 *
 * What a teacher can do here:
 *   * change the paper's details (title, session, school name, watermark, answer key,
 *     duration). Questions and marks are fixed once a paper is generated;
 *   * pick any earlier version from the dropdown, see what differs from the paper as it
 *     stands, and restore its details.
 *
 * What a restore does NOT do: it never changes which questions the paper carries or how
 * they are arranged. The panel says so when an older version differs structurally.
 * Restoring appends a new version; nothing in the history is rewritten.
 */
import { useCallback, useEffect, useState } from 'react';
import { api } from '@/lib/api';
import type { Paper, PaperEditInput, RevisionDetail, RevisionDiff, RevisionSummary } from '@/lib/types';

const ACTION_LABEL: Record<string, string> = {
  baseline: 'Baseline',
  create: 'Generated',
  export: 'Downloaded',
  edit: 'Edited',
  restore: 'Restored',
};

const FIELD_LABEL: Record<string, string> = {
  title_en: 'Title',
  title_ur: 'Urdu title',
  session_label: 'Session',
  school_name: 'School name',
  watermark_text: 'Watermark',
  show_answer_key: 'Answer key printed',
  duration_minutes: 'Duration (minutes)',
  code: 'Paper code',
  variant_code: 'Variant letter',
  total_marks: 'Total marks',
  pattern_code: 'Pattern',
};

function when(iso: string): string {
  return new Date(iso).toLocaleString('en-PK', { dateStyle: 'medium', timeStyle: 'short' });
}

function show(v: unknown): string {
  if (v === null || v === undefined || v === '') return '—';
  if (typeof v === 'boolean') return v ? 'yes' : 'no';
  return String(v);
}

export default function PaperVersions({
  paper,
  reloadKey,
  onPaperChanged,
}: {
  paper: Paper;
  reloadKey: number;
  onPaperChanged: (p: Paper) => void;
}) {
  const [revisions, setRevisions] = useState<RevisionSummary[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [detail, setDetail] = useState<RevisionDetail | null>(null);
  const [diff, setDiff] = useState<RevisionDiff | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState<PaperEditInput>({});

  const loadList = useCallback(() => {
    api
      .revisions(paper.id)
      .then((rows) => {
        setRevisions(rows);
        setSelected((cur) => cur ?? rows.find((r) => r.is_current)?.revision_no ?? rows[0]?.revision_no ?? null);
      })
      .catch((e) => setError(e.message));
  }, [paper.id]);

  useEffect(() => {
    loadList();
  }, [loadList, reloadKey, paper.title_en, paper.session_label]);

  useEffect(() => {
    if (selected === null) return;
    api.revision(paper.id, selected).then(setDetail).catch((e) => setError(e.message));
    const current = revisions.find((r) => r.is_current)?.revision_no;
    if (current !== undefined && current !== selected) {
      api.revisionDiff(paper.id, selected).then(setDiff).catch((e) => setError(e.message));
    } else {
      setDiff(null);
    }
  }, [paper.id, selected, revisions]);

  function startEditing() {
    setForm({
      title_en: paper.title_en,
      session_label: paper.session_label ?? '',
      school_name: paper.school_name,
      watermark_text: paper.watermark_text ?? '',
      show_answer_key: paper.show_answer_key,
      duration_minutes: paper.duration_minutes,
    } as PaperEditInput);
    setEditing(true);
    setNotice(null);
  }

  async function saveEdit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const next = await api.paperEdit(paper.id, form);
      onPaperChanged(next);
      setEditing(false);
      setNotice('Saved. The change is in the version history.');
      loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save');
    } finally {
      setBusy(false);
    }
  }

  async function restore() {
    if (selected === null || !detail) return;
    if (!window.confirm(`Restore the details from v${selected}? Questions and their order do not change.`)) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.revisionRestore(paper.id, selected);
      onPaperChanged(r.paper);
      const structural = r.not_applied.structure_changed;
      setNotice(
        r.applied_fields.length === 0
          ? `Nothing to restore: the paper already has v${selected}'s details.`
          : `Restored ${r.applied_fields.map((f) => FIELD_LABEL[f] ?? f).join(', ')} from v${selected} ` +
              `as version v${r.new_revision_no}.` +
              (structural
                ? ' The questions in that version differ from this paper and were not changed.'
                : ''),
      );
      loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not restore');
    } finally {
      setBusy(false);
    }
  }

  const current = revisions.find((r) => r.is_current);

  return (
    <section data-testid="paper-versions" className="card mb-5 p-4 text-sm print:hidden">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold text-gray-900">Details and version history</h2>
        {!editing && (
          <button className="btn-ghost" onClick={startEditing} data-testid="edit-details">
            Edit details
          </button>
        )}
      </div>

      {notice && (
        <p className="mb-3 rounded bg-emerald-50 px-3 py-2 text-xs text-emerald-900" data-testid="versions-notice">
          {notice}
        </p>
      )}
      {error && <p className="mb-3 rounded bg-red-50 px-3 py-2 text-xs text-red-800">{error}</p>}

      {editing && (
        <form onSubmit={saveEdit} className="mb-4 grid gap-3 sm:grid-cols-2" data-testid="edit-form">
          <label className="sm:col-span-2">
            <span className="label">Title</span>
            <input
              className="input"
              value={form.title_en ?? ''}
              onChange={(e) => setForm({ ...form, title_en: e.target.value })}
              required
            />
          </label>
          <label>
            <span className="label">Session</span>
            <input
              className="input"
              value={form.session_label ?? ''}
              onChange={(e) => setForm({ ...form, session_label: e.target.value })}
            />
          </label>
          <label>
            <span className="label">School name</span>
            <input
              className="input"
              value={form.school_name ?? ''}
              onChange={(e) => setForm({ ...form, school_name: e.target.value })}
              required
            />
          </label>
          <label>
            <span className="label">Watermark</span>
            <input
              className="input"
              value={form.watermark_text ?? ''}
              onChange={(e) => setForm({ ...form, watermark_text: e.target.value })}
            />
          </label>
          <label>
            <span className="label">Duration (minutes)</span>
            <input
              className="input"
              type="number"
              min={5}
              max={300}
              value={form.duration_minutes ?? 60}
              onChange={(e) => setForm({ ...form, duration_minutes: Number(e.target.value) })}
            />
          </label>
          <label className="flex items-center gap-2 sm:col-span-2">
            <input
              type="checkbox"
              checked={Boolean(form.show_answer_key)}
              onChange={(e) => setForm({ ...form, show_answer_key: e.target.checked })}
            />
            Print the answer key
          </label>
          <div className="flex gap-2 sm:col-span-2">
            <button className="btn-primary" disabled={busy} type="submit">
              Save details
            </button>
            <button className="btn-ghost" type="button" onClick={() => setEditing(false)}>
              Cancel
            </button>
          </div>
          <p className="text-xs text-gray-500 sm:col-span-2">
            Questions, marks and the order of questions are fixed once a paper is generated.
          </p>
        </form>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2">
          <span className="label mb-0">Version</span>
          <select
            className="input w-auto py-1"
            data-testid="version-select"
            value={selected ?? ''}
            onChange={(e) => setSelected(Number(e.target.value))}
          >
            {revisions.map((r) => (
              <option key={r.revision_no} value={r.revision_no}>
                v{r.revision_no} · {ACTION_LABEL[r.action] ?? r.action} · {when(r.created_at)}
                {r.is_current ? ' (current)' : ''}
              </option>
            ))}
          </select>
        </label>
        {current && selected !== current.revision_no && (
          <button className="btn-primary" disabled={busy || !detail} onClick={() => void restore()} data-testid="restore-version">
            Restore this version’s details
          </button>
        )}
      </div>

      {detail && (
        <div className="mt-3 rounded border border-gray-200 p-3" data-testid="version-detail">
          <p className="text-xs text-gray-700">
            <strong>v{detail.revision_no}</strong> · {ACTION_LABEL[detail.action] ?? detail.action}
            {detail.actor_email ? ` by ${detail.actor_email}` : ''} · {when(detail.created_at)}
            {detail.is_current && <span className="ml-2 badge bg-emerald-100 text-emerald-800">current</span>}
          </p>
          {detail.note && <p className="mt-1 text-xs text-gray-600">{detail.note}</p>}

          {selected !== null && current && selected !== current.revision_no && diff && (
            <div className="mt-3" data-testid="version-diff">
              <p className="mb-2 text-xs font-semibold text-gray-800">
                {diff.identical
                  ? 'Identical to the current paper.'
                  : `Differences from the current paper (v${current.revision_no}):`}
              </p>
              {diff.meta_changes.length > 0 && (
                <table className="mb-2 w-full text-xs">
                  <thead>
                    <tr className="text-left text-gray-500">
                      <th className="py-1">Detail</th>
                      <th className="py-1">In v{detail.revision_no}</th>
                      <th className="py-1">Now</th>
                      <th className="py-1">Restorable</th>
                    </tr>
                  </thead>
                  <tbody>
                    {diff.meta_changes.map((c) => (
                      <tr key={c.field} className="border-t border-gray-100">
                        <td className="py-1">{FIELD_LABEL[c.field] ?? c.field}</td>
                        <td className="py-1">{show(c.from)}</td>
                        <td className="py-1">{show(c.to)}</td>
                        <td className="py-1">{c.editable ? 'yes' : 'no (fixed)'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {diff.structure_changed && (
                <p className="rounded bg-amber-50 px-2 py-1 text-xs text-amber-900" data-testid="structure-warning">
                  Questions differ: {diff.items_added.length} added, {diff.items_removed.length} removed,{' '}
                  {diff.items_moved.length} moved. A restore never changes questions, so this difference stays.
                </p>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
