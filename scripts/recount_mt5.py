#!/usr/bin/env python3
"""MEGA-TURN #5 live recount (Part C verification). Reads disk and the scratch DB; writes nothing.

Usage: python scripts/recount_mt5.py --db backend/expansion/phase_b_validation.db --out docs/evidence/mt5_recount.json

Checks, all computed now and not restated from earlier reports:
  * every file in data/raw/past_papers and data/raw/model_papers hashes to a pdf_files row
  * pdf_files rows by doc_type and by exclusion; searchable documents
  * pdf_pages rows by status (ok / text_unavailable)
  * questions by source_type and class, from the scratch DB
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    args.db = args.db.resolve()
    if "dev.db" in args.db.name:
        raise SystemExit("refusing: dev.db is not a recount target")

    files = sorted([*ROOT.joinpath("data/raw/past_papers").glob("*.pdf"),
                    *ROOT.joinpath("data/raw/model_papers").glob("*.pdf")])
    disk = {sha256(p): p for p in files}
    c = sqlite3.connect(args.db)
    rows = c.execute("select sha256, local_path, doc_type, excluded_reason, page_count from pdf_files").fetchall()
    by_sha = {r[0]: r for r in rows}
    matched = [s for s in disk if s in by_sha]
    orphans = [str(p.name) for s, p in disk.items() if s not in by_sha]
    missing_on_disk = []
    for sha, local, *_ in rows:
        f = ROOT / "data" / "raw" / local if not local.startswith("data/") else ROOT / local
        if not f.exists() and sha not in disk:
            missing_on_disk.append(local)

    pages = c.execute("select status, count(*) from pdf_pages group by status").fetchall()
    doc_types = Counter(r[2] for r in rows)
    excluded = Counter(r[3] for r in rows if r[3])
    searchable = sum(1 for r in rows if not r[3])
    q_src = c.execute("select source_type, status, count(*) from questions group by 1, 2").fetchall()
    q_cls = c.execute("select class_level, count(*) from questions where status='approved' group by 1").fetchall()

    report = {
        "db": str(args.db.relative_to(ROOT)),
        "files_on_disk_total": len(files),
        "files_on_disk_unique_sha256": len(disk),
        "note_copies": "3 BIEK PDFs exist twice (past_papers and model_papers copies); the unique count is the library count",
        "files_matching_an_index_row_by_sha256": len(matched),
        "files_without_index_row": orphans,
        "index_rows": len(rows),
        "index_rows_without_file": missing_on_disk,
        "doc_types": dict(doc_types),
        "excluded_reasons": dict(excluded),
        "searchable_documents": searchable,
        "pages_by_status": {s: n for s, n in pages},
        "questions_by_source_type_and_status": [list(r) for r in q_src],
        "approved_questions_by_class": {str(k): v for k, v in q_cls},
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
