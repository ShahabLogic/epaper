"""WeasyPrint PDF renderer.

Engine choice is evidence-based: WeasyPrint + Pango produced correct Nastaliq
shaping, RTL, watermarks, OMR bubbles and math glyphs in the Phase-0 probe
(docs/evidence/pdf-render-probe.pdf). ReportLab would have required
arabic-reshaper/bidi workarounds and manual bubble placement.

Binding obligations implemented here (see docs/03-seed-content-strategy-FINAL.md §3.3):
  1. Footer attribution on EVERY page when the paper contains any Tier A question.
  2. "About This Paper" block on the LAST page listing every dataset used.
Both are emitted from this module, not from a template the caller can alter.
"""
from __future__ import annotations

import html as _html
import re
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
try:
    from weasyprint import HTML
except (ImportError, OSError):
    HTML = None

from app.config import FONT_DIR, SCHOOL_NAME_PLACEHOLDER, TEMPLATE_DIR
from app.export.obligations import (
    LICENSES_URL,
    REMOVED_ANSWER,
    REMOVED_NOTICE,
    collect_sources,
    item_removed,
    obligations_for,
)

ROMAN_LOWER = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x",
               "xi", "xii", "xiii", "xiv", "xv", "xvi", "xvii", "xviii", "xix", "xx"]

URDU_LETTERS = set(
    "ءآأؤإئابتثجحخدذرزسشصضطظعغفقكلمنهوىيپچژکگیھےۃ"
)

_env = Environment(
    loader=FileSystemLoader(str(TEMPLATE_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)

SUPERSCRIPT = {"0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴",
               "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
               "-": "⁻", "+": "⁺"}

# Latin/numeric runs, including trailing superscripts, so "40ms\u207b\u00b9" stays one isolate
_SUP = "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207a\u207b"
_LTR_RUN = re.compile(
    rf"[A-Za-z][A-Za-z0-9.{_SUP}\u2212\-]*[A-Za-z0-9){_SUP}]"
    rf"|[0-9]+(?:\.[0-9]+)?[{_SUP}]*"
)

_ENTITY = r"&(?:#x?[0-9a-fA-F]+|[a-zA-Z]+);"
# entity-first alternation: guarantees we never wrap text inside an entity
_TOKEN = re.compile(rf"({_ENTITY})|({_LTR_RUN.pattern})")


def _normalise_math(text: str) -> str:
    """Turn LaTeX-ish superscripts from the source data into real Unicode superscripts.

    Handles three forms seen in UrduMMLU:
        'ms^{-2}'  braced, ASCII minus
        's^2'      bare digit
        'Nm^\u22121' bare, Unicode minus (U+2212)  <-- was rendering a literal caret
    """
    def repl(m):
        return "".join(SUPERSCRIPT.get(c, c) for c in m.group(1))

    text = re.sub(r"\^\{([-+0-9\u2212\u2013]+)\}", repl, text)      # braced
    text = re.sub(r"\^([-+0-9\u2212\u2013])", repl, text)             # bare, unbraced
    return text


def _safe_urdu(text: str | None) -> str | None:
    """Escape, normalise maths, then isolate Latin/numeric runs so the RTL
    bidi algorithm does not reorder 'ms-2' or '0.3' against the Urdu."""
    if not text:
        return None
    # Some source rows contain pre-escaped HTML entities (&amp;#x27; etc.). Unescape
    # first, then escape exactly once, or the entities leak into the rendered page.
    out = _html.escape(_normalise_math(_html.unescape(text)))
    # Wrap LTR runs, but never match inside an HTML entity (&amp;, &#x27;, ...):
    # entities win the alternation, so "&#x27;" is not carved up by the run pattern.
    def _wrap(m):
        if m.group(1):
            return m.group(1)
        return f'<span class="ltr">{m.group(2)}</span>'
    out = _TOKEN.sub(_wrap, out)
    return _html.escape(f"\u200f") + out + _html.escape(f"\u200f")


_CHAPTER_TITLES = {
    1: "Physical Quantities and Measurements",
    2: "Kinematics",
    3: "Dynamics",
    4: "Turning Effect of Forces",
    5: "Gravitation",
    6: "Work and Energy",
    7: "Properties of Matter",
    8: "Thermal Properties of Matter",
    9: "Transfer of Heat",
}


def _collect_sources(paper) -> list[dict]:
    """Thin wrapper: the derivation lives in `app.export.obligations` so DOCX and QTI
    cannot disagree with the PDF about what this paper used."""
    return [
        {
            "dataset": s.dataset, "url": s.url, "license": s.license,
            "license_url": s.license_url, "upstream": s.upstream, "count": s.count,
        }
        for s in collect_sources(paper)
    ]


def render_paper_pdf(paper) -> bytes:
    sections = []
    mcq_items: list[dict] = []
    mcq_index = 0

    for sec in paper.sections:
        # group items back into their printed sub-questions (Q.2, Q.3, ...) or one flat block
        groups: dict[object, list] = {}
        for it in sorted(sec.items, key=lambda i: i.sort_order):
            groups.setdefault(it.block_label or "", []).append(it)

        raw_blocks = []
        for label, group in groups.items():
            items = []
            for item in group:
                q = item.question
                # Slice 2.5: a slot whose question was purged prints the withdrawal
                # notice and NOTHING else — no stem, no options, no Urdu. Suppressing
                # the fields here (rather than in the template) means there is no code
                # path that can render the withdrawn text by accident.
                removed = item_removed(item)
                row = {
                    "n": len(items) + 1,
                    "code": q.code,
                    "removed": removed,
                    "marks": item.marks,
                    "chapter_no": q.chapter_no,
                    "chapter_title": _CHAPTER_TITLES.get(q.chapter_no, ""),
                    "stem_en": None if removed else q.stem_en,
                    "stem_ur": None if removed else _safe_urdu(q.stem_ur),
                    "answer_en": None if removed else q.answer_en,
                    "options": [] if removed else [
                        {"label": o.label, "text": _safe_urdu(o.text) or "", "is_correct": o.is_correct}
                        for o in q.options
                    ],
                    "tier": q.tier,
                    "source_dataset": q.source_dataset,
                    "upstream_source_name": q.upstream_source_name,
                    "attribution_text": q.attribution_text,
                }
                if q.item_type == "mcq":
                    mcq_index += 1
                    row["mcq_no"] = mcq_index
                    # A withdrawn MCQ keeps its number so the OMR sheet still lines up
                    # with the questions that remain — it just has nothing to mark.
                    mcq_items.append({
                        "n": mcq_index,
                        "answer": "—" if removed else _correct_label(q),
                        "removed": removed,
                    })
                items.append(row)

            attempt = group[0].block_attempt or sec.items_to_attempt
            if attempt < len(items):
                block_marks = f"Attempt any {attempt} of {len(items)}"
            else:
                block_marks = f"Attempt all {len(items)}" if len(items) > 1 else ""
            raw_blocks.append({
                "label": label,
                # NB: never call this key "items" — Jinja resolves `blk.items`
                # to dict.items() and the loop dies. (See session dead-ends.)
                "qs": items,
                "items_to_attempt": attempt,
                "marks_label": block_marks,
                "is_sub_block": bool(label),
            })

        flat = [i for blk in raw_blocks for i in blk["qs"]]
        sections.append(
            {
                "code": sec.code,
                "title_en": sec.title_en,
                "instruction_en": sec.instruction_en,
                "items_to_attempt": sec.items_to_attempt,
                "marks_per_item": sec.marks_per_item,
                "section_marks": sec.section_marks,
                "marks_label": (
                    f"Attempt {sec.items_to_attempt} of {len(flat)}"
                    if sec.items_to_attempt < len(flat)
                    else f"Attempt all {len(flat)}"
                ),
                "blocks": raw_blocks,
                # Flat view kept for the answer key and any template loop that
                # does not care about baskets.
                "qs": flat,
            }
        )

    answer_key = [
        {
            "code": s["code"],
            "title": s["title_en"],
            "rows": [
                {
                    "n": it["n"],
                    "stem": REMOVED_NOTICE if it["removed"] else (it["stem_en"] or (it["stem_ur"] or "")),
                    # A purged item's answer is exactly what must not be reprinted.
                    "answer": REMOVED_ANSWER if it["removed"] else _answer_text(it),
                }
                for it in s["qs"]
            ],
        }
        for s in sections
    ]

    ob = obligations_for(paper)
    for _s in sections:
        _s["cognitive_note"] = ob.cognitive.get("section_notes", {}).get(_s["code"])

    html = _env.get_template("paper.html").render(
        paper=paper,
        sections=sections,
        mcq_items=mcq_items,
        answer_key=answer_key,
        sources=ob.sources,
        # the About This Paper prose, from the same module the DOCX and QTI use
        about_paragraphs=ob.about_paragraphs,
        contains_tier_a=ob.contains_tier_a,
        contains_ai=ob.contains_ai,
        ai_count=ob.ai_count,
        # --- Slice 2.5: takedown. The words are obligations.py's, not this file's ---
        removed_notice=REMOVED_NOTICE,
        removed_answer=REMOVED_ANSWER,
        contains_removed=ob.contains_removed,
        removed_count=ob.removed_count,
        # The footer is composed once, in Python, from the shared obligations. The
        # template must not assemble it from pieces: it used to append its own Tier B
        # clause, so a Tier B paper printed the clause twice in two wordings
        # (found by tests/test_export_obligations_single_source.py, R-41).
        footer_text=ob.footer_attribution or "",
        # --- Tier B disclosure (confirmed spec, 2026-10-07) ------------------
        # Printed on EVERY paper, whether or not the pool was used, so a reader can
        # tell what state the school was in when the paper was made.
        tier_b_enabled=ob.tier_b_enabled,
        contains_tier_b=ob.contains_tier_b,
        tier_b_upstreams=ob.tier_b_upstreams,
        licenses_url=LICENSES_URL,
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        school_name=paper.school_name or SCHOOL_NAME_PLACEHOLDER,
        watermark=paper.watermark_text or paper.school_name or "",
        chapter_titles=_CHAPTER_TITLES,
        urdu_letters=URDU_LETTERS,
        sub_labels=ROMAN_LOWER,
    )
    if HTML is None:
        raise RuntimeError("PDF generation requires WeasyPrint and system cairo/pango libraries.")
    return HTML(string=html, base_url=str(FONT_DIR)).write_pdf()


def _correct_label(q) -> str:
    for o in q.options:
        if o.is_correct:
            return o.label
    return "—"


def _answer_text(item: dict) -> str:
    if item.get("options"):
        correct = [o for o in item["options"] if o["is_correct"]]
        if correct:
            return f"({correct[0]['label']}) {correct[0]['text']}"
        return "—"
    return item.get("answer_en") or "—"
