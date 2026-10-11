"""Phase E: printable OMR answer sheets, A4, built with PyMuPDF. No client-side JavaScript.

Layout (points, A4 = 595 x 842):
  header   school, exam title, date, paper code
  student  optional: roll-number grid (6 columns x 10 digits), name, class, signature box
  MCQ grid 4 columns of questions; each row: number, then `choices` bubbles (A..D or A..E)
  footer   page number
Every bubble is one closed circle drawn as one path, so the bubble count can be read back
from the PDF (and is, in the tests).
"""
from __future__ import annotations

try:
    import pymupdf
except ImportError:
    pymupdf = None

A4 = (595.0, 842.0)
MARGIN = 36.0
BUBBLE_R = 4.5
STYLES = ("circle", "circle_letter", "filled_oval")
MAX_QUESTIONS = 100          # one page; more would need a second sheet (not built)
ROLL_COLUMNS = 6
ROLL_DIGITS = 10


def _bubble(page, cx: float, cy: float, style: str, letter: str | None = None) -> None:
    fill = (0, 0, 0) if style == "filled_oval" else None
    page.draw_circle((cx, cy), BUBBLE_R, color=(0, 0, 0), fill=fill, width=0.7)
    if style == "circle_letter" and letter:
        page.insert_text((cx - 2.2, cy + 2.4), letter, fontsize=6.5, fontname="helv", color=(0, 0, 0))


def layout_counts(questions: int, choices: int, student_info: bool) -> dict:
    """What the sheet will contain, computed before drawing (and checked against the drawing)."""
    mcq = questions * choices
    roll = ROLL_COLUMNS * ROLL_DIGITS if student_info else 0
    return {"mcq_bubbles": mcq, "roll_bubbles": roll, "total_bubbles": mcq + roll}


def render_omr_pdf(*, questions: int, choices: int = 4, student_info: bool = True,
                   bubble_style: str = "circle", school_name: str = "", exam_title: str = "",
                   exam_date: str = "", paper_code: str = "") -> bytes:
    if not (1 <= questions <= MAX_QUESTIONS):
        raise ValueError(f"questions must be between 1 and {MAX_QUESTIONS}")
    if choices not in (4, 5):
        raise ValueError("choices must be 4 or 5")
    if bubble_style not in STYLES:
        raise ValueError(f"bubble_style must be one of {', '.join(STYLES)}")
    if pymupdf is None:
        raise RuntimeError("OMR PDF generation requires PyMuPDF.")
    letters = "ABCDE"[:choices]
    doc = pymupdf.open()
    page = doc.new_page(width=A4[0], height=A4[1])
    # header
    page.insert_text((MARGIN, MARGIN + 14), school_name[:80] or "School", fontsize=13, fontname="helv")
    page.insert_text((MARGIN, MARGIN + 32), exam_title[:90] or "Examination", fontsize=11, fontname="helv")
    right = f"Date: {exam_date[:20]}    Paper code: {paper_code[:30]}"
    page.insert_text((A4[0] - MARGIN - 230, MARGIN + 14), right, fontsize=8.5, fontname="helv")
    page.draw_line((MARGIN, MARGIN + 42), (A4[0] - MARGIN, MARGIN + 42), width=0.6)
    y = MARGIN + 60
    if student_info:
        # roll number: one column per digit place, bubbles 0-9 top to bottom
        page.insert_text((MARGIN, y + 8), "Roll number (fill one bubble per column):", fontsize=8.5, fontname="helv")
        y0 = y + 20
        for col in range(ROLL_COLUMNS):
            cx = MARGIN + 12 + col * 22
            for d in range(ROLL_DIGITS):
                cy = y0 + 8 + d * 11
                _bubble(page, cx, cy, bubble_style, str(d))
        # name / class / signature to the right of the grid
        gx = MARGIN + 150
        page.insert_text((gx, y + 28), "Student name: ______________________________", fontsize=9, fontname="helv")
        page.insert_text((gx, y + 50), "Class / section: ____________", fontsize=9, fontname="helv")
        page.insert_text((gx, y + 72), "Candidate signature:", fontsize=9, fontname="helv")
        page.draw_rect(pymupdf.Rect(gx, y + 78, gx + 170, y + 118), color=(0, 0, 0), width=0.6)
        y = y0 + ROLL_DIGITS * 11 + 22
        page.draw_line((MARGIN, y), (A4[0] - MARGIN, y), width=0.4)
        y += 14
    # MCQ grid
    page.insert_text((MARGIN, y + 8), "Mark ONE answer per question. Use a dark pen or pencil; fill the bubble completely.",
                     fontsize=8, fontname="helv")
    y += 20
    col_w = (A4[0] - 2 * MARGIN) / 4
    rows = -(-questions // 4)
    for q in range(1, questions + 1):
        col, row = (q - 1) % 4, (q - 1) // 4
        x = MARGIN + col * col_w
        cy = y + row * 18 + 9
        page.insert_text((x, cy + 3), f"{q}.", fontsize=8.5, fontname="helv")
        for i, letter in enumerate(letters):
            _bubble(page, x + 22 + i * 17, cy, bubble_style, letter)
    # footer
    page.insert_text((A4[0] / 2 - 20, A4[1] - MARGIN), "Page 1 of 1", fontsize=8, fontname="helv")
    out = doc.tobytes()
    doc.close()
    return out


def count_bubbles(pdf_bytes: bytes) -> int:
    """Read the bubbles back from a rendered sheet: closed circles of bubble size."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    page = doc[0]
    n = 0
    for d in page.get_drawings():
        r = d["rect"]
        if 8.0 <= r.width <= 10.0 and 8.0 <= r.height <= 10.0 and abs(r.width - r.height) < 0.5:
            n += 1
    doc.close()
    return n


def render_png(pdf_bytes: bytes, dpi: int = 150) -> bytes:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    png = doc[0].get_pixmap(dpi=dpi).tobytes("png")
    doc.close()
    return png
