'use client';

/**
 * SloProvenanceBadge — where a cognitive (SLO) TAG came from.
 *
 * This is the tag's provenance, kept separate from the question's own provenance
 * (Authored / Board past paper / UrduMMLU…), which the ProvenanceBadge shows. A question
 * can be from UrduMMLU and carry a tag we authored, or carry an inference we made.
 * Conflating the two would hide the inference, which is the one thing the teacher must see.
 */

export type SloSource = 'board' | 'authored' | 'school_certified' | 'inferred';

const INFERRED_TIP =
  'We mapped this question to a cognitive level using our own classifier. The source document does not specify a level.';

export function SloProvenanceBadge({
  source,
  board,
  school,
}: {
  source: SloSource;
  board?: string | null;
  /** the school whose administrator certified the tag (Slice 8) */
  school?: string | null;
}) {
  if (source === 'school_certified') {
    return (
      <span className="badge border border-emerald-300 bg-emerald-50 text-emerald-900" data-slo-source="school_certified"
        title="A school administrator certified this tag for this school only. The source document still does not certify the level.">
        School-certified SLO{school ? ` · ${school}` : ''}
      </span>
    );
  }
  if (source === 'board') {
    return (
      <span className="badge border border-emerald-200 bg-emerald-100 text-emerald-800" data-slo-source="board">
        Board SLO · {board ?? 'board'}
      </span>
    );
  }
  if (source === 'authored') {
    return (
      <span className="badge border border-sky-200 bg-sky-100 text-sky-800" data-slo-source="authored">
        Authored SLO
      </span>
    );
  }
  return (
    <span
      className="badge border border-amber-300 bg-amber-100 text-amber-900"
      title={INFERRED_TIP}
      data-slo-source="inferred"
    >
      Inferred SLO · not board-certified
    </span>
  );
}
