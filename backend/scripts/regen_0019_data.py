"""Rebuild migrations/data/0019_mt6_auto_drafts.json from a SQLite bank that already has the
MT6-0019 rows (read-only). Used because the original file was lost from the workspace (R-81).

Usage:  python scripts/regen_0019_data.py [path/to/source.db]
Default source is the Phase 0 production backup. The source is opened read-only and never written.
Each row keeps the migration's contract: a `_options` list, and `source_note` WITHOUT the
"MT6-0019 import | " prefix that 0019 adds back.
"""
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
DEFAULT = HERE / "backups" / "dev_before_production_20261011-094050.db"
OUT = HERE / "migrations" / "data" / "0019_mt6_auto_drafts.json"
MARKER_PREFIX = "MT6-0019 import"
COLUMNS = ['code', 'class_level', 'subject', 'chapter_no', 'item_type', 'language', 'difficulty',
           'bloom_level', 'marks', 'stem_en', 'stem_ur', 'answer_en', 'answer_ur', 'source_dataset',
           'source_url', 'license', 'license_url', 'attribution_text', 'ingested_at', 'source_type',
           'tier', 'upstream_source_name', 'upstream_source_url', 'board', 'year', 'session', 'tags',
           'source_note']


def main(src: Path) -> None:
    con = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        f"SELECT id, {', '.join(COLUMNS)} FROM questions "
        "WHERE source_note LIKE ? AND status = 'draft' ORDER BY id",
        (MARKER_PREFIX + "%",)).fetchall()
    out_rows = []
    for r in rows:
        d = {c: r[c] for c in COLUMNS}
        note = d["source_note"] or ""
        if note.startswith(MARKER_PREFIX + " | "):
            note = note[len(MARKER_PREFIX) + 3:]
        elif note.startswith(MARKER_PREFIX):
            note = note[len(MARKER_PREFIX):].lstrip(" |")
        d["source_note"] = note
        opts = con.execute(
            "SELECT label, text, is_correct, sort_order FROM question_options "
            "WHERE question_id = ? ORDER BY sort_order, id", (r["id"],)).fetchall()
        d["_options"] = [{"label": o["label"], "text": o["text"], "is_correct": bool(o["is_correct"]),
                          "sort_order": o["sort_order"]} for o in opts]
        out_rows.append(d)
    doc = {"source": "regenerated from bank rows tagged MT6-0019 import (R-81)",
           "source_db": src.name, "count": len(out_rows), "columns": COLUMNS,
           "options_total": sum(len(d["_options"]) for d in out_rows), "rows": out_rows}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {OUT} rows={len(out_rows)} options={doc['options_total']}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT)
