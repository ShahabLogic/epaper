"""CSV / XLSX question import: reading, column mapping, and row validation.

Design notes
------------

* **Nothing is written until the teacher confirms.** `preview()` parses and validates
  and returns everything the UI needs; `prepare_insert()` produces ORM objects only.
  The router calls them in that order, so an invalid row can never reach the database.
* **The mapping is explicit.** We *suggest* a mapping from the header row, but the
  teacher can override every field. Nothing is guessed silently at insert time.
* **Every row is validated on its own** and the errors are returned per row so the UI
  can show them next to the offending cell.
* CSV and XLSX are read with the standard library and `openpyxl` respectively; no
  pandas, no Excel COM, no network.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

# --------------------------------------------------------------------------- schema
#: the fields a teacher can map onto, in the order the UI shows them
FIELD_SPECS: list[dict] = [
    {"key": "question_text", "label": "Question text", "required": True,
     "help": "The question itself. Urdu or English."},
    {"key": "option_1", "label": "Option A", "required": False, "help": "MCQ only."},
    {"key": "option_2", "label": "Option B", "required": False, "help": "MCQ only."},
    {"key": "option_3", "label": "Option C", "required": False, "help": "MCQ only."},
    {"key": "option_4", "label": "Option D", "required": False, "help": "MCQ only."},
    {"key": "correct_option", "label": "Correct option", "required": False,
     "help": "A–D, 1–4, or the exact option text."},
    {"key": "answer", "label": "Answer / model answer", "required": False,
     "help": "Short and long questions."},
    {"key": "class", "label": "Class", "required": True, "help": "1–12."},
    {"key": "subject", "label": "Subject", "required": True, "help": "e.g. Physics."},
    {"key": "chapter", "label": "Chapter", "required": True, "help": "Chapter number."},
    {"key": "difficulty", "label": "Difficulty", "required": False,
     "help": "easy · medium · hard (default medium)."},
    {"key": "marks", "label": "Marks", "required": True, "help": "Default per item type."},
    {"key": "item_type", "label": "Item type", "required": True,
     "help": "mcq · short · long."},
    {"key": "board", "label": "Board", "required": False,
     "help": "Only if the item came from a board paper."},
    {"key": "year", "label": "Year", "required": False, "help": "Board paper year."},
    {"key": "session", "label": "Session", "required": False,
     "help": "e.g. Annual-I, 1st Term."},
    {"key": "tags", "label": "Tags", "required": False,
     "help": "Comma-separated; stored on the item."},
]

FIELD_KEYS = [f["key"] for f in FIELD_SPECS]
REQUIRED_KEYS = [f["key"] for f in FIELD_SPECS if f["required"]]

#: header aliases used to *suggest* a mapping (never to bypass it)
ALIASES: dict[str, set[str]] = {
    "question_text": {"question", "question text", "questiontext", "stem", "q", "text",
                      "سوال", "سوالات"},
    "option_1": {"option a", "optiona", "opt a", "opt1", "option 1", "option1", "a",
                 "choice a", "choice1"},
    "option_2": {"option b", "optionb", "opt b", "opt2", "option 2", "option2", "b",
                 "choice b", "choice2"},
    "option_3": {"option c", "optionc", "opt c", "opt3", "option 3", "option3", "c",
                 "choice c", "choice3"},
    "option_4": {"option d", "optiond", "opt d", "opt4", "option 4", "option4", "d",
                 "choice d", "choice4"},
    "correct_option": {"correct", "correct option", "correctoption", "answer key",
                       "key", "correct choice", "right option", "ans"},
    "answer": {"answer", "model answer", "solution", "explanation", "جواب"},
    "class": {"class", "grade", "class level", "classlevel", "std", "level"},
    "subject": {"subject", "paper", "coursename", "subject name", "مضمون"},
    "chapter": {"chapter", "chapter no", "chapterno", "chapter number", "ch", "ch no",
                "unit", "chapter_no", "باب"},
    "difficulty": {"difficulty", "level of difficulty", "hardness"},
    "marks": {"marks", "mark", "points", "score", "weightage"},
    "item_type": {"item type", "itemtype", "type", "question type", "questiontype",
                  "kind", "format"},
    "board": {"board", "bise", "board name", "exam board"},
    "year": {"year", "yr", "exam year", "session year"},
    "session": {"session", "term", "exam session"},
    "tags": {"tags", "tag", "labels", "keywords", "topics"},
}

ITEM_TYPES = {"mcq", "short", "long", "mcqs", "short question", "long question"}
ITEM_TYPE_MAP = {
    "mcq": "mcq", "mcqs": "mcq", "multiple choice": "mcq", "objective": "mcq",
    "short": "short", "short question": "short", "short questions": "short", "sq": "short",
    "long": "long", "long question": "long", "long questions": "long", "lq": "long",
    "subjective": "long", "extended": "long",
}
DIFFICULTIES = {"easy", "medium", "hard", "e", "m", "h"}
DIFFICULTY_MAP = {"easy": "easy", "e": "easy", "medium": "medium", "m": "medium",
                  "moderate": "medium", "hard": "hard", "h": "hard", "difficult": "hard"}
DEFAULT_MARKS = {"mcq": 1, "short": 2, "long": 5}


class ImportError_(ValueError):
    """A problem with the file as a whole (not with one row)."""


# --------------------------------------------------------------------------- reading
def _sniff_delimiter(sample: str) -> str:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        return ","


def read_table(filename: str, data: bytes) -> list[list[str]]:
    """Read a CSV or XLSX upload into a list of string rows (header first)."""
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        try:
            from openpyxl import load_workbook
        except ImportError as exc:  # pragma: no cover - openpyxl ships with the app
            raise ImportError_("Excel support is not installed on this server") from exc
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.active
        rows = []
        for raw in ws.iter_rows(values_only=True):
            rows.append(["" if c is None else str(c) for c in raw])
        wb.close()
        return rows
    if name.endswith((".csv", ".txt", ".tsv")) or not name:
        text = data.decode("utf-8-sig", errors="replace")
        delimiter = _sniff_delimiter(text[:4096])
        return [row for row in csv.reader(io.StringIO(text), delimiter=delimiter)]
    raise ImportError_("Only .csv and .xlsx files are supported")


def _norm_header(cell: str) -> str:
    return re.sub(r"[\s_\-.#/]+", " ", (cell or "").strip().lower()).strip()


def detect_columns(rows: list[list[str]]) -> list[str]:
    """The header row, with blank headers given a positional placeholder."""
    if not rows:
        raise ImportError_("The file is empty")
    header = [c.strip() for c in rows[0]]
    out = []
    for i, c in enumerate(header):
        out.append(c if c else f"Column {i + 1}")
    return out


def suggest_mapping(columns: Iterable[str]) -> dict[str, str]:
    """Best-effort header → field mapping. The teacher can change every entry."""
    mapping: dict[str, str] = {}
    used: set[str] = set()
    normed = [(c, _norm_header(c)) for c in columns]

    for field in FIELD_KEYS:
        aliases = ALIASES.get(field, set()) | {field, field.replace("_", " ")}
        for column, norm in normed:
            if column in used:
                continue
            if norm in aliases:
                mapping[field] = column
                used.add(column)
                break
    return mapping


# --------------------------------------------------------------------------- helpers
def _clean(value: Any) -> str:
    return ("" if value is None else str(value)).strip()


def _as_int(value: str) -> Optional[int]:
    m = re.search(r"-?\d+", _clean(value))
    return int(m.group()) if m else None


def _looks_urdu(text: str) -> bool:
    return bool(re.search(r"[\u0600-\u06FF]", text))


def _letter_for(index: int) -> str:
    return "ABCD"[index] if index < 4 else chr(ord("A") + index)


def _correct_index(raw: str, options: list[str]) -> Optional[int]:
    """Accept A–D, 1–4, 'a)', or the exact text of an option."""
    token = _clean(raw)
    if not token:
        return None
    m = re.fullmatch(r"\(?([A-Da-d1-4])\)?[.)]?", token)
    if m:
        ch = m.group(1).upper()
        idx = int(ch) - 1 if ch.isdigit() else ord(ch) - ord("A")
        return idx if 0 <= idx < len(options) else None
    lowered = token.casefold()
    for i, opt in enumerate(options):
        if opt.casefold() == lowered:
            return i
    return None


# --------------------------------------------------------------------------- validation
def validate_rows(
    rows: list[list[str]],
    mapping: dict[str, str],
    *,
    columns: list[str],
    existing_stems: set[str] | None = None,
) -> tuple[list[dict], dict]:
    """Validate every data row.

    Returns `(rows, summary)` where each row is

        {row_no, raw, values, errors, warnings, prepared}

    `prepared` is present only when the row has no errors — it is exactly what the
    insert step will write, so what the teacher reviews is what gets stored.
    """
    body = rows[1:]
    if not body:
        raise ImportError_("The file has a header row but no data rows")

    col_index = {name: i for i, name in enumerate(columns)}
    # field -> column position, resolved through the teacher's mapping
    field_pos: dict[str, int] = {}
    for field, column in (mapping or {}).items():
        if field in FIELD_KEYS and column in col_index:
            field_pos[field] = col_index[column]

    unknown_fields = [f for f in (mapping or {}) if f not in FIELD_KEYS]
    unmapped_required = [f for f in REQUIRED_KEYS if f not in field_pos]

    stems = existing_stems or set()
    seen_in_file: dict[str, int] = {}
    out: list[dict] = []
    counts = {"total": 0, "valid": 0, "invalid": 0, "warnings": 0}

    for offset, raw_row in enumerate(body):
        row_no = offset + 2  # 1-based, and the header is row 1
        if not any(_clean(c) for c in raw_row):
            continue  # silently skip blank spacer rows
        counts["total"] += 1

        values = {
            field: _clean(raw_row[pos]) if pos < len(raw_row) else ""
            for field, pos in field_pos.items()
        }
        errors: list[str] = []
        warnings: list[str] = []

        text = values.get("question_text", "")
        if not text:
            errors.append("Question text is required.")
        elif len(text) < 5:
            errors.append("Question text is too short to be usable.")

        item_type_raw = values.get("item_type", "").casefold().strip()
        item_type = ITEM_TYPE_MAP.get(item_type_raw)
        if not item_type_raw:
            errors.append("Item type is required (mcq, short or long).")
        elif not item_type:
            errors.append(f"Unknown item type '{values['item_type']}' — use mcq, short or long.")

        class_level = _as_int(values.get("class", ""))
        if values.get("class") and class_level is None:
            errors.append("Class must be a number between 1 and 12.")
        elif class_level is None:
            errors.append("Class is required.")
        elif not 1 <= class_level <= 12:
            errors.append(f"Class {class_level} is outside 1–12.")

        subject = values.get("subject", "")
        if not subject:
            errors.append("Subject is required.")

        chapter_no = _as_int(values.get("chapter", ""))
        if values.get("chapter") and chapter_no is None:
            errors.append("Chapter must be a number.")
        elif chapter_no is None:
            errors.append("Chapter is required.")
        elif chapter_no < 1:
            errors.append("Chapter must be 1 or higher.")

        difficulty_raw = values.get("difficulty", "").casefold().strip()
        difficulty = DIFFICULTY_MAP.get(difficulty_raw, "medium")
        if difficulty_raw and difficulty_raw not in DIFFICULTIES:
            warnings.append(f"Difficulty '{values['difficulty']}' not recognised — using medium.")

        marks = _as_int(values.get("marks", ""))
        if values.get("marks") and marks is None:
            errors.append("Marks must be a number.")
        elif marks is None and item_type:
            marks = DEFAULT_MARKS[item_type]
            warnings.append(f"Marks not given — defaulted to {marks} for {item_type}.")
        elif marks is not None and not 1 <= marks <= 50:
            errors.append("Marks must be between 1 and 50.")

        options = [_clean(values.get(f"option_{i}", "")) for i in range(1, 5)]
        filled = [o for o in options if o]
        correct_idx: Optional[int] = None

        if item_type == "mcq":
            if len(filled) < 2:
                errors.append("An MCQ needs at least two options.")
            raw_correct = values.get("correct_option", "")
            if not raw_correct:
                errors.append("An MCQ needs the correct option (A–D, 1–4, or the option text).")
            else:
                correct_idx = _correct_index(raw_correct, [o for o in options])
                if correct_idx is None:
                    errors.append(f"Correct option '{raw_correct}' does not match any option.")
        elif item_type in {"short", "long"}:
            if filled:
                warnings.append("Options supplied for a non-MCQ item — they were ignored.")
            if not values.get("answer", ""):
                warnings.append("No model answer — the item will print without one.")

        year_raw = values.get("year", "")
        year = _as_int(year_raw) if year_raw else None
        if year_raw and (year is None or not 1900 <= year <= 2100):
            warnings.append(f"Year '{year_raw}' looks wrong — it was left blank.")
            year = None

        tags = [t.strip() for t in re.split(r"[,;|]", values.get("tags", "")) if t.strip()]

        prepared = None
        if not errors:
            prepared = {
                "class_level": class_level,
                "subject": subject,
                "chapter_no": chapter_no,
                "item_type": item_type,
                "difficulty": difficulty,
                "marks": marks,
                "language": "ur" if _looks_urdu(text) else "en",
                "text": text,
                "options": [
                    {"label": _letter_for(i), "text": o, "is_correct": i == correct_idx}
                    for i, o in enumerate(options) if o
                ],
                "answer": values.get("answer", ""),
                "board": values.get("board") or None,
                "year": year,
                "session": values.get("session") or None,
                "tags": tags or None,
            }
            fingerprint = hashlib.sha1(
                re.sub(r"\s+", " ", text).casefold().encode("utf-8")
            ).hexdigest()
            if fingerprint in seen_in_file:
                warnings.append(f"Same text as row {seen_in_file[fingerprint]} in this file.")
            else:
                seen_in_file[fingerprint] = row_no
            if fingerprint in stems:
                warnings.append("Looks like a duplicate of a question already in the bank.")

        if errors:
            counts["invalid"] += 1
        else:
            counts["valid"] += 1
        if warnings:
            counts["warnings"] += 1

        out.append({
            "row_no": row_no,
            "values": values,
            "errors": errors,
            "warnings": warnings,
            "prepared": prepared,
        })

    summary = {
        **counts,
        "mapped_fields": sorted(field_pos),
        "unmapped_required_fields": unmapped_required,
        "unknown_fields": unknown_fields,
        "can_import": counts["invalid"] == 0 and not unmapped_required and counts["valid"] > 0,
    }
    return out, summary


# --------------------------------------------------------------------------- insert
def prepare_insert(row: dict, *, code: str, school_id: int, school_name: str,
                   user_email: str) -> dict:
    """Turn one validated row into the exact dictionary of column values to store."""
    p = row["prepared"]
    if p is None:  # pragma: no cover - guarded by the caller
        raise ImportError_("Row was not valid; refusing to build an insert")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {
        "code": code,
        "school_id": school_id,
        "class_level": p["class_level"],
        "subject": p["subject"],
        "chapter_no": p["chapter_no"],
        "item_type": p["item_type"],
        "language": p["language"],
        "difficulty": p["difficulty"],
        "bloom_level": 1,
        "marks": p["marks"],
        "stem_en": p["text"] if p["language"] == "en" else None,
        "stem_ur": p["text"] if p["language"] == "ur" else None,
        "answer_en": p["answer"] or None,
        # six mandatory provenance fields — an import is authored-by-this-school content
        "source_dataset": f"Teacher import — {school_name}",
        "source_url": None,
        "license": "School-owned upload",
        "license_url": None,
        "attribution_text": f"Imported by {user_email} for {school_name} on {now[:10]}",
        "ingested_at": now,
        "source_type": "teacher_imported",
        "status": "approved",
        "tier": "C",
        "board": p["board"],
        "year": p["year"],
        "session": p["session"],
        "tags": p["tags"],
        "options": p["options"],
    }


# --------------------------------------------------------------------------- template
TEMPLATE_HEADERS = [
    "question_text", "option_1", "option_2", "option_3", "option_4", "correct_option",
    "answer", "class", "subject", "chapter", "difficulty", "marks", "item_type",
    "board", "year", "session", "tags",
]

TEMPLATE_ROWS = [
    # one example row per item type, exactly as a teacher would fill it in
    [
        "A body of mass 2 kg accelerates at 3 m/s². What force acts on it?",
        "3 N", "5 N", "6 N", "9 N", "C", "", "9", "Physics", "3", "easy", "1", "mcq",
        "", "", "", "force,newton",
    ],
    [
        "Define inertia and state the factor on which it depends.",
        "", "", "", "", "", "Inertia is the tendency of a body to resist a change in its state of rest or motion. It depends on mass.",
        "9", "Physics", "3", "easy", "2", "short", "", "", "", "newton's laws",
    ],
    [
        "Derive the relation v = f λ and use it to find the wavelength of a 340 m/s sound wave of frequency 170 Hz.",
        "", "", "", "", "", "v = fλ → λ = v / f = 340 / 170 = 2 m.",
        "9", "Physics", "9", "medium", "5", "long", "BISE Attock", "2024", "Annual-I", "waves",
    ],
]


def template_csv() -> bytes:
    """The downloadable template: headers plus one filled example per item type."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(TEMPLATE_HEADERS)
    for row in TEMPLATE_ROWS:
        writer.writerow(row)
    return buf.getvalue().encode("utf-8")
