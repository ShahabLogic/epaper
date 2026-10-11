"""DOCX export — the editable copy of a paper.

Why this exists: a Pakistani school office edits the paper it prints. A PDF that cannot
be touched forces them to retype the whole thing, which is how attribution gets lost.
This exporter produces a document they can open in Word/LibreOffice, edit and print —
with every licence obligation already in place: the repeating footer, the source table,
the Tier B state, and the link to the public licence record.

It is deliberately built on the SAME facts as the PDF (`app.export.obligations`), so the
two formats cannot disagree about what the paper used.

Urdu: Word renders Urdu correctly when a run declares the complex-script font and RTL.
`_urdu_run()` does that; Nastaliq is named first with Naskh as the fallback family, and
if the reader's machine has neither, Word substitutes rather than dropping the text
(which is why the Urdu is always accompanied by its English stem where one exists).
"""
from __future__ import annotations

import io
from datetime import datetime, timezone

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from app.export.obligations import (
    ABOUT_HEADING,
    REMOVED_ANSWER,
    REMOVED_NOTICE,
    TIER_B_BADGE,
    item_removed,
    obligations_for,
)

URDU_FONT = "Noto Nastaliq Urdu"
URDU_FALLBACK = "Noto Naskh Arabic"


# --------------------------------------------------------------------------- helpers
def _set_urdu(run) -> None:
    """Declare the complex-script font on a run and mark it right-to-left."""
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.append(fonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs"):
        fonts.set(qn(attr), URDU_FONT if attr == "w:cs" else URDU_FALLBACK)
    rtl = OxmlElement("w:rtl")
    rtl.set(qn("w:val"), "1")
    rpr.append(rtl)


def _rtl_paragraph(paragraph) -> None:
    """Paragraph-level bidi so the whole line reads right-to-left."""
    ppr = paragraph._p.get_or_add_pPr()
    bidi = OxmlElement("w:bidi")
    ppr.append(bidi)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT


def _is_urdu(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06ff" for ch in text)


def _para(container, text: str = "", *, bold=False, italic=False, size=None,
          align=None, space_after=None, color=None):
    p = container.add_paragraph()
    if text:
        run = p.add_run(text)
        run.bold = bold
        run.italic = italic
        if size:
            run.font.size = Pt(size)
        if color:
            run.font.color.rgb = RGBColor.from_string(color)
        if _is_urdu(text):
            _set_urdu(run)
            _rtl_paragraph(p)
    if align is not None:
        p.alignment = align
    if space_after is not None:
        p.paragraph_format.space_after = Pt(space_after)
    return p


def _shade(cell, hex_fill: str) -> None:
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), hex_fill)
    tcpr.append(shd)


def _footer_text(section, text: str) -> None:
    """Put the attribution string in the repeating page footer."""
    para = section.footer.paragraphs[0]
    para.text = ""
    run = para.add_run(text)
    run.font.size = Pt(7)
    run.font.color.rgb = RGBColor.from_string("555555")
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER


# --------------------------------------------------------------------------- document
def render_paper_docx(paper) -> bytes:
    """Return the .docx bytes for a paper."""
    ob = obligations_for(paper)
    doc = Document()

    # ---- page setup: A4, modest margins, a footer on every page ---------------
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21.0), Cm(29.7)
    for attr in ("top_margin", "bottom_margin"):
        setattr(section, attr, Cm(1.5))
    for attr in ("left_margin", "right_margin"):
        setattr(section, attr, Cm(1.8))
    if ob.footer_attribution:
        _footer_text(section, ob.footer_attribution)

    # ---- cover ---------------------------------------------------------------
    _para(doc, paper.school_name, bold=True, size=16, align=WD_ALIGN_PARAGRAPH.CENTER,
          space_after=2)
    _para(doc, f"{paper.session_label or 'Examination'} · Academic Session 2026–2027",
          size=9, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=8)
    _para(doc, paper.title_en, bold=True, size=13, align=WD_ALIGN_PARAGRAPH.CENTER,
          space_after=2)
    if paper.variant_code:
        _para(doc, f"VARIANT {paper.variant_code}", bold=True, size=12,
              align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6,
              color="B45309")

    meta = doc.add_table(rows=1, cols=4)
    meta.style = "Table Grid"
    meta.alignment = WD_TABLE_ALIGNMENT.CENTER
    for cell, label, value in zip(
        meta.rows[0].cells,
        ("Class", "Subject", "Time", "Theory Marks"),
        (paper.class_level, paper.subject, f"{paper.duration_minutes} min",
         paper.total_marks),
    ):
        cell.text = ""
        p = cell.paragraphs[0]
        p.add_run(f"{label}\n").bold = True
        p.add_run(str(value))
        for r in p.runs:
            r.font.size = Pt(9)

    if paper.pattern and paper.pattern.practical_marks:
        _para(doc, f"Practical: {paper.pattern.practical_marks} marks — assessed "
                   "separately, not on this theory paper.", size=9, space_after=1)
    if paper.pattern:
        _para(doc, f"Pattern: {paper.pattern.name} — {paper.pattern.status}. "
                   f"Paper code {paper.code}.",
              size=8, color="555555", space_after=8)

    roll = doc.add_table(rows=2, cols=3)
    roll.style = "Table Grid"
    for cell, label in zip(roll.rows[0].cells, ("Roll No.", "Student Name", "Section")):
        cell.text = ""
        cell.paragraphs[0].add_run(label).bold = True
    for cell in roll.rows[1].cells:
        cell.paragraphs[0].add_run(" ")
    doc.add_paragraph()

    _para(doc, "Instructions", bold=True, size=10, space_after=3)
    for line in (
        "Write your roll number and name in the space provided above.",
        f"This paper has {len(paper.sections)} sections. Answer on the answer-book "
        "provided, except Section A, which is to be marked on the OMR sheet.",
        "Objective and subjective parts are printed on separate pages. Do not detach "
        "any page.",
        "Attempt the paper according to the instructions given at the head of each section.",
        "Marks are shown in the right margin. Neat and legible handwriting will be "
        "appreciated.",
        "Use of any electronic device is strictly prohibited.",
    ):
        p = doc.add_paragraph(line, style="List Number")
        for r in p.runs:
            r.font.size = Pt(9)

    # ---- sections ------------------------------------------------------------
    for sec in paper.sections:
        doc.add_page_break()
        _para(doc, f"SECTION {sec.code} — {sec.title_en}", bold=True, size=12,
              align=WD_ALIGN_PARAGRAPH.CENTER, space_after=1)
        if ob.cognitive.get("section_notes", {}).get(sec.code):
            # Package B: the inline note when this section's cognitive split is our inference
            _para(doc, ob.cognitive["section_notes"][sec.code], bold=True, size=9,
                  align=WD_ALIGN_PARAGRAPH.CENTER, space_after=2)
        if sec.instruction_en:
            _para(doc, f"{sec.instruction_en} · Marks: {sec.section_marks} "
                       f"({sec.marks_per_item} mark"
                       f"{'s' if sec.marks_per_item != 1 else ''} each)",
                  size=9, align=WD_ALIGN_PARAGRAPH.CENTER, italic=True, space_after=6)

        # keep the printed sub-question structure (Q.2 "attempt any five of eight")
        blocks: dict[object, list] = {}
        for item in sorted(sec.items, key=lambda i: i.sort_order):
            blocks.setdefault(item.block_label or "", []).append(item)

        for label, group in blocks.items():
            if label:
                _para(doc, f"{label}. {group[0].block_attempt or len(group)} of "
                           f"{len(group)} to be attempted.", bold=True, size=10,
                      space_after=3)
            for idx, item in enumerate(group, start=1):
                q = item.question
                tag = " [TB]" if q.tier == "B" else ""
                number = f"{idx}." if not label else f"({_roman(idx)})"
                # Slice 2.5: a withdrawn question contributes the notice and nothing
                # else. The notice comes from obligations.py, so the DOCX cannot end
                # up with a second, differently-worded copy of it.
                if item_removed(item):
                    _para(doc, f"{number} {REMOVED_NOTICE}", size=9, italic=True,
                          color="7C2D12", space_after=4)
                    doc.add_paragraph()
                    continue
                # stem: English where we have it, Urdu below, right-to-left
                stem_en = getattr(q, "stem_en", None)
                if stem_en:
                    _para(doc, f"{number} {stem_en}{tag}", size=10, space_after=1)
                if getattr(q, "stem_ur", None):
                    _para(doc, q.stem_ur, size=11, space_after=1)
                elif not stem_en:
                    _para(doc, f"{number} {getattr(q, 'stem', '')}{tag}", size=10,
                          space_after=1)

                for opt in q.options:
                    mark = " ✔" if opt.is_correct else ""
                    line = f"({opt.label}) {opt.text or ''}{mark}"
                    p = _para(doc, line, size=9, space_after=0)
                    if _is_urdu(line):
                        _rtl_paragraph(p)
                if not q.options:
                    _para(doc, f"Answer: {_model_answer(q)}", size=9, italic=True,
                          space_after=0)
                doc.add_paragraph()

    # ---- answer key ----------------------------------------------------------
    if paper.show_answer_key:
        doc.add_page_break()
        _para(doc, "ANSWER KEY", bold=True, size=12,
              align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
        key = doc.add_table(rows=1, cols=3)
        key.style = "Table Grid"
        for cell, label in zip(key.rows[0].cells, ("Q.", "Section", "Answer")):
            cell.text = ""
            cell.paragraphs[0].add_run(label).bold = True
            _shade(cell, "F2F2F2")
        n = 0
        for sec in paper.sections:
            for item in sorted(sec.items, key=lambda i: i.sort_order):
                n += 1
                row = key.add_row().cells
                row[0].text = str(n)
                row[1].text = sec.code
                # A purged item's model answer is the content itself — it does not
                # travel with the key.
                row[2].text = (REMOVED_ANSWER if item_removed(item)
                               else _model_answer(item.question))
        _para(doc, f"Answer key for {paper.title_en}"
                   + (f" — Variant {paper.variant_code}" if paper.variant_code else ""),
              size=8, color="555555", space_after=0)

    # ---- About This Paper ----------------------------------------------------
    doc.add_page_break()
    _para(doc, ABOUT_HEADING, bold=True, size=12, space_after=6)
    _para(doc, "This is the editable DOCX companion to the printable PDF; both are "
               "generated from the same paper record and carry the same licence notes.",
          size=8, italic=True, color="555555", space_after=6)

    info = doc.add_table(rows=0, cols=2)
    info.style = "Table Grid"
    for label, value in (
        ("Paper code", paper.code),
        ("Variant", paper.variant_code or "— (single paper)"),
        ("Generated", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")),
        ("Randomisation seed", str(paper.shuffle_seed)),
        ("Total questions", str(sum(len(s.items) for s in paper.sections))),
    ):
        cells = info.add_row().cells
        cells[0].text = label
        cells[0].paragraphs[0].runs[0].bold = True
        cells[1].text = value

    _para(doc, "Data sources used in this paper", bold=True, size=10, space_after=3)
    src = doc.add_table(rows=1, cols=4)
    src.style = "Table Grid"
    for cell, label in zip(src.rows[0].cells,
                           ("Dataset / source", "Original examination source",
                            "Licence", "Questions")):
        cell.text = ""
        cell.paragraphs[0].add_run(label).bold = True
        _shade(cell, "F2F2F2")
    for s in ob.sources:
        cells = src.add_row().cells
        cells[0].text = f"{s.dataset}\n{s.url or ''}".strip()
        cells[1].text = s.upstream or "—"
        cells[2].text = f"{s.license}\n{s.license_url or ''}".strip()
        cells[3].text = str(s.count)

    _para(doc, "Licence notes", bold=True, size=10, space_after=3)
    for line in ob.about_paragraphs:
        _para(doc, line, size=9, space_after=3)

    if ob.contains_tier_b:
        _para(doc, f"Tier B: {TIER_B_BADGE}", size=9, bold=True, space_after=3)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


ROMAN = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii",
         "xiii", "xiv", "xv", "xvi", "xvii", "xviii", "xix", "xx"]


def _roman(n: int) -> str:
    return ROMAN[n - 1] if 1 <= n <= len(ROMAN) else str(n)


def _model_answer(q) -> str:
    """The answer as a marker would write it: option text for MCQs, model answer
    otherwise. Mirrors `pdf.renderer._answer_text` so the two keys cannot diverge."""
    if q.options:
        correct = [o for o in q.options if o.is_correct]
        if correct:
            o = correct[0]
            return f"({o.label}) {o.text}" if o.text else f"({o.label})"
        return "—"
    return (q.answer_en or "").strip() or "—"
