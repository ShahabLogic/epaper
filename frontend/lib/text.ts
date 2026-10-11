/** Mirrors the backend's PDF normaliser so the UI and the printed paper agree. */
const SUP: Record<string, string> = {
  '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴',
  '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹',
  '-': '⁻', '+': '⁺',
};

const LATEX_BRACED = /\^\{([-+0-9]+)\}/g;
const LATEX_BARE = /\^([-+0-9])\b/g;
const ENTITIES: Record<string, string> = { '&#x27;': "'", '&#39;': "'", '&amp;': '&', '&quot;': '"', '&lt;': '<', '&gt;': '>' };

const toSuper = (s: string) => [...s].map((c) => SUP[c] ?? c).join('');

/**
 * Does this string contain Arabic-script text?
 *
 * The single definition of "this is Urdu", shared by every surface that has to
 * choose a font for it — the question bank, the paper preview, and anywhere else
 * that follows. Both callers previously declared their own copy of this regex;
 * they drifted into only one of them applying the Nastaliq class, which is how
 * Urdu question stems rendered in Nastaliq while their own answer options fell
 * back to the system sans-serif. One detector, one font decision.
 *
 * Range U+0600–U+06FF covers Arabic, Persian and Urdu. It deliberately says
 * nothing about language: an option reading "800 ملی میٹر" is half digits and
 * still has to be set in Nastaliq.
 */
export function isUrdu(text: string | null | undefined): boolean {
  return !!text && /[\u0600-\u06ff]/.test(text);
}

/**
 * Shown where a withdrawn question was (Slice 2.5 takedown). The exporters use the same
 * sentence: backend/app/export/obligations.py REMOVED_NOTICE. A source-level test pins the
 * two strings together, so they cannot drift apart.
 */
export const REMOVED_NOTICE =
  'Content removed. This question was withdrawn at the request of the rights-holder and is no longer shown.';

/** Clean question text for display: unescape entities, convert LaTeX superscripts. */
export function clean(text: string | null | undefined): string {
  if (!text) return '';
  let out = text;
  for (const [entity, ch] of Object.entries(ENTITIES)) out = out.split(entity).join(ch);
  out = out.replace(LATEX_BRACED, (_m, g: string) => toSuper(g));
  out = out.replace(LATEX_BARE, (_m, g: string) => toSuper(g));
  return out;
}
