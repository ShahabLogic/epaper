'use client';

/**
 * ProvenanceBadge — the single renderer for the fixed badge vocabulary.
 *
 * The label, the explanation and the source link all come from the server
 * (`app/provenance.py`), so the UI cannot drift from the PDF. Hovering shows the
 * tooltip; when the item names a source, the badge is a link to it.
 */
import type { Badge } from '@/lib/types';

const STYLE: Record<string, string> = {
  Authored: 'bg-sky-100 text-sky-800 border-sky-200',
  'Board past paper': 'bg-emerald-100 text-emerald-800 border-emerald-200',
  'Model paper': 'bg-lime-100 text-lime-900 border-lime-300',
  'CC-BY-4.0': 'bg-teal-100 text-teal-800 border-teal-200',
  'Teacher-imported': 'bg-violet-100 text-violet-800 border-violet-200',
  'AI-generated': 'bg-fuchsia-100 text-fuchsia-800 border-fuchsia-200',
  Quarantined: 'bg-amber-100 text-amber-900 border-amber-300',
  'Superseded scheme': 'bg-orange-100 text-orange-900 border-orange-300',
};

function chipClass(label: string): string {
  const base = label.split(' · ')[0];
  return STYLE[base] ?? 'bg-gray-100 text-gray-700 border-gray-200';
}

function Chip({ badge, small }: { badge: Badge; small?: boolean }) {
  const content = (
    <span
      title={badge.tooltip}
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-medium ${chipClass(
        badge.label,
      )} ${small ? 'text-[10px]' : 'text-[11px]'}`}
    >
      {badge.label}
      {badge.link ? <span aria-hidden>↗</span> : null}
    </span>
  );
  if (!badge.link) return content;
  return (
    <a href={badge.link} target="_blank" rel="noreferrer noopener" className="hover:underline">
      {content}
    </a>
  );
}

export default function ProvenanceBadge({ badge, small }: { badge: Badge; small?: boolean }) {
  if (!badge) return null;
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <Chip badge={badge} small={small} />
      {badge.secondary?.map((b) => <Chip key={b.label} badge={b} small />)}
    </span>
  );
}
