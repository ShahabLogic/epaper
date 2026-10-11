'use client';

/**
 * SloTaggingPanel — the cognitive-tag review queue on /admin/review (Package B).
 *
 * Every Tier A MCQ and every authored question is in the queue. Rows the heuristic had a cue
 * for carry a proposal (confirm / override / skip). Rows it had no cue for are classified by
 * hand (assign K / U / A, or skip). Skipped rows stay untagged permanently.
 *
 * Nothing on this panel writes to the question bank. Every button changes a proposal row
 * only. Committing decided tags is a separate step, after sign-off.
 */
import { useCallback, useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { clean, isUrdu } from '@/lib/text';
import type { SloTagRow, SloTagSummary } from '@/lib/types';
import { SloProvenanceBadge } from '@/components/slo-provenance';

type Level = 'K' | 'U' | 'A';
type Tab = 'tier_a' | 'authored' | 'ambiguous';

const LEVEL_NAME: Record<Level, string> = { K: 'Knowledge', U: 'Understanding', A: 'Application' };
const STATE_CHIP: Record<SloTagRow['state'], string> = {
  pending: 'bg-gray-100 text-gray-700',
  confirmed: 'bg-emerald-100 text-emerald-800',
  overridden: 'bg-violet-100 text-violet-800',
  assigned: 'bg-emerald-100 text-emerald-800',
  skipped: 'bg-slate-200 text-slate-700',
  ambiguous: 'bg-gray-200 text-gray-800',
};

function confidenceLabel(c: number | null): string {
  if (c === null) return '—';
  if (c >= 0.8) return `high (${c.toFixed(2)})`;
  if (c >= 0.6) return `medium (${c.toFixed(2)})`;
  return `low (${c.toFixed(2)})`;
}

export default function SloTaggingPanel() {
  const [tab, setTab] = useState<Tab>('tier_a');
  const [summary, setSummary] = useState<SloTagSummary | null>(null);
  const [rows, setRows] = useState<SloTagRow[]>([]);
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [overrideLevel, setOverrideLevel] = useState<Record<number, Level>>({});

  const load = useCallback(() => {
    api.sloSummary().then(setSummary).catch((e) => setError(e.message));
    api.sloQueue(tab).then(setRows).catch((e) => setError(e.message));
  }, [tab]);

  useEffect(() => {
    load();
  }, [load]);

  async function decide(
    row: SloTagRow,
    decision: 'confirm' | 'override' | 'assign' | 'skip',
    level?: Level,
  ) {
    setBusy(row.proposal_id);
    setError(null);
    try {
      const lv = level ?? overrideLevel[row.proposal_id] ?? row.proposed_level ?? undefined;
      const updated = await api.sloDecide(row.proposal_id, { decision, level: lv });
      setRows((rs) => rs.map((r) => (r.proposal_id === updated.proposal_id ? updated : r)));
      api.sloSummary().then(setSummary).catch(() => undefined);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not record the decision');
    } finally {
      setBusy(null);
    }
  }

  const tabLabel = (t: Tab) => {
    if (!summary) return t === 'ambiguous' ? 'Untagged / skipped' : t === 'tier_a' ? 'Tier A MCQs' : 'Authored';
    if (t === 'tier_a') return `Tier A MCQs (${summary.totals.tier_a})`;
    if (t === 'authored') return `Authored (${summary.totals.authored})`;
    return `Untagged / skipped (${summary.untagged})`;
  };

  // Proposals first, then the rows a person must classify.
  const proposalRows = rows.filter((r) => r.group === 'proposal');
  const manualRows = rows.filter((r) => r.group === 'manual');

  function renderRow(r: SloTagRow) {
    const stem = r.stem_ur || r.stem_en || '';
    const urdu = isUrdu(stem);
    const isManual = r.group === 'manual';
    const decided =
      r.state === 'confirmed' || r.state === 'overridden' || r.state === 'assigned' || r.state === 'skipped';
    return (
      <li key={r.proposal_id} className="py-3" data-testid="queue-row" data-group={r.group}>
        <div className="flex flex-wrap items-center gap-2 text-xs text-gray-600">
          <span className="font-mono text-gray-900">{r.code}</span>
          <span>Ch. {r.chapter_no}</span>
          <span>{r.item_type}</span>
          <span>{r.tier === 'A' ? 'Tier A · UrduMMLU' : r.source_type}</span>
          <SloProvenanceBadge source={r.slo_source} board={null} />
          <span className={`badge ${STATE_CHIP[r.state]}`} data-testid="row-state">
            {r.state}
          </span>
        </div>

        <p className={`mt-1 whitespace-pre-line text-gray-900 ${urdu ? 'urdu' : ''}`} dir={urdu ? 'rtl' : 'ltr'}>
          {clean(stem) || <em className="text-gray-500">(no stem text)</em>}
        </p>
        {r.options.length > 0 && (
          <ol className="mt-1 grid grid-cols-2 gap-x-4 text-xs text-gray-700">
            {r.options.map((o) => (
              <li key={o.label} className={o.is_correct ? 'font-semibold text-emerald-800' : ''}>
                {o.label}. <span className={isUrdu(o.text) ? 'urdu' : ''}>{clean(o.text)}</span>
              </li>
            ))}
          </ol>
        )}

        {isManual ? (
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-gray-700">
            <span className="font-medium text-amber-900">No decisive cue — classify manually.</span>
            {r.final_level && (
              <span>
                Decision:{' '}
                <strong>
                  {r.final_level} · {LEVEL_NAME[r.final_level]}
                </strong>
                {r.final_slo && <span className="text-gray-500"> ({r.final_slo.code})</span>}
              </span>
            )}
            {(['K', 'U', 'A'] as Level[]).map((L) => (
              <button
                key={L}
                type="button"
                className="rounded border border-gray-300 px-2 py-1 text-xs hover:bg-gray-50"
                disabled={busy === r.proposal_id}
                onClick={() => decide(r, 'assign', L)}
                data-testid={`btn-assign-${L}`}
              >
                Assign {L}
              </button>
            ))}
            <button
              type="button"
              className="rounded border border-gray-300 px-2 py-1 text-xs"
              disabled={busy === r.proposal_id}
              onClick={() => decide(r, 'skip')}
              data-testid="btn-skip"
            >
              Skip (stays untagged)
            </button>
          </div>
        ) : (
          <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-gray-700">
            <span>
              Proposed:{' '}
              <strong>
                {r.proposed_level ? `${r.proposed_level} · ${LEVEL_NAME[r.proposed_level]}` : '—'}
              </strong>
              {r.proposed_slo && <span className="text-gray-500"> ({r.proposed_slo.code})</span>}
            </span>
            <span>Confidence: {confidenceLabel(r.confidence)}</span>
            {r.final_level && (
              <span>
                Decision:{' '}
                <strong>
                  {r.final_level} · {LEVEL_NAME[r.final_level]}
                </strong>
                {r.final_slo && <span className="text-gray-500"> ({r.final_slo.code})</span>}
              </span>
            )}
            <span className="flex items-center gap-2">
              <button
                type="button"
                className="btn-primary px-2 py-1 text-xs"
                disabled={busy === r.proposal_id}
                onClick={() => decide(r, 'confirm')}
                data-testid="btn-confirm"
              >
                Confirm
              </button>
              <select
                className="input w-auto py-0.5 text-xs"
                aria-label="Override level"
                value={overrideLevel[r.proposal_id] ?? r.proposed_level ?? 'U'}
                onChange={(e) =>
                  setOverrideLevel((m) => ({ ...m, [r.proposal_id]: e.target.value as Level }))
                }
              >
                <option value="K">K · Knowledge</option>
                <option value="U">U · Understanding</option>
                <option value="A">A · Application</option>
              </select>
              <button
                type="button"
                className="rounded border border-gray-300 px-2 py-1 text-xs"
                disabled={busy === r.proposal_id}
                onClick={() => decide(r, 'override')}
              >
                Override
              </button>
              <button
                type="button"
                className="rounded border border-gray-300 px-2 py-1 text-xs"
                disabled={busy === r.proposal_id}
                onClick={() => decide(r, 'skip')}
              >
                Skip
              </button>
            </span>
            {decided && <span className="text-gray-500">(decided — you can revise until commit)</span>}
          </div>
        )}
        {!isManual && (
          <p className="mt-1 text-[11px] text-gray-500">
            Basis:{' '}
            {isUrdu(r.basis) ? (
              // Urdu basis text is set in Nastaliq like every other Urdu element (test_ui_urdu_fonts)
              <span className="urdu inline-block" style={{ fontSize: '0.95rem' }}>
                {r.basis}
              </span>
            ) : (
              r.basis
            )}
          </p>
        )}
      </li>
    );
  }

  return (
    <section className="card mt-8 p-5 text-sm" data-testid="slo-tagging-panel">
      <h2 className="text-base font-semibold text-gray-900">Cognitive-tag review (SLO)</h2>
      <p className="mt-1 text-xs text-gray-600">
        Levels follow the BISE Attock TOS definitions. A heuristic proposes a level where it has a cue; a
        person classifies the rest. Tier A tags are <strong>inferred</strong> (our classification, not the
        board&apos;s). Our own questions are <strong>authored</strong>. Nothing here changes the question bank
        until you sign off, and committing is a separate step.
      </p>

      {summary && (
        <div className="mt-4 space-y-2" data-testid="summary-line">
          <p className="rounded bg-gray-50 px-3 py-2 text-xs text-gray-800">
            Tier A: <strong>{summary.tier_a.tagged} inferred</strong> (avg confidence{' '}
            {summary.tier_a.avg_confidence_tagged ?? '—'}). Authored:{' '}
            <strong>{summary.authored.tagged} tagged</strong>. Undecided Tier A: {summary.tier_a.undecided} of{' '}
            {summary.totals.tier_a}. Untagged / skipped: {summary.untagged}.
          </p>
          <div className="grid gap-3 md:grid-cols-2">
            {(['tier_a', 'authored'] as const).map((p) => {
              const s = summary[p];
              const total = s.levels.K + s.levels.U + s.levels.A;
              return (
                <div key={p} className="rounded border border-gray-200 p-3" data-testid={`summary-${p}`}>
                  <div className="font-medium text-gray-900">
                    {p === 'tier_a' ? 'Tier A MCQs' : 'Authored questions'}
                  </div>
                  <div className="text-xs text-gray-600">
                    {s.proposed} with a heuristic proposal (avg confidence {s.avg_confidence ?? '—'}) · {s.ambiguous}{' '}
                    for manual classification
                  </div>
                  <div className="mt-2 text-xs text-gray-700">
                    Proposed distribution: K {s.levels.K} · U {s.levels.U} · A {s.levels.A}
                    {total > 0 && (
                      <span className="text-gray-500">
                        {' '}
                        ({Math.round((100 * s.levels.K) / total)}/{Math.round((100 * s.levels.U) / total)}/
                        {Math.round((100 * s.levels.A) / total)}%)
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      <div className="mt-4 flex flex-wrap gap-2 border-b border-gray-200 pb-2">
        {(['tier_a', 'authored', 'ambiguous'] as Tab[]).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className={`rounded px-3 py-1 text-xs ${
              tab === t ? 'bg-brand-600 text-white' : 'bg-gray-100 text-gray-700'
            }`}
            data-testid={`tab-${t}`}
          >
            {tabLabel(t)}
          </button>
        ))}
      </div>

      {error && <p className="mt-3 rounded bg-red-50 px-3 py-2 text-xs text-red-800">{error}</p>}

      {tab === 'ambiguous' ? (
        <>
          <p className="mt-3 text-xs text-gray-600">
            The untagged list: questions that were skipped, or still await a manual level. Untagged is not the
            same as wrongly tagged.
          </p>
          <ul className="mt-3 divide-y divide-gray-100" data-testid="queue-rows">
            {rows.map(renderRow)}
            {rows.length === 0 && <li className="py-3 text-xs text-gray-500">Nothing is untagged.</li>}
          </ul>
        </>
      ) : (
        <>
          <h3 className="mt-4 text-xs font-semibold uppercase tracking-wide text-gray-600" data-testid="group-proposals">
            Heuristic proposals ({proposalRows.length})
          </h3>
          <ul className="mt-1 divide-y divide-gray-100" data-testid="queue-rows">
            {proposalRows.map(renderRow)}
            {proposalRows.length === 0 && <li className="py-3 text-xs text-gray-500">None.</li>}
          </ul>
          <h3 className="mt-6 text-xs font-semibold uppercase tracking-wide text-amber-900" data-testid="group-manual">
            Needs your call ({manualRows.length})
          </h3>
          <ul className="mt-1 divide-y divide-gray-100">
            {manualRows.map(renderRow)}
            {manualRows.length === 0 && <li className="py-3 text-xs text-gray-500">None.</li>}
          </ul>
        </>
      )}
    </section>
  );
}
