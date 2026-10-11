#!/usr/bin/env python3
"""Phase C: build the PDF library index from the manifest and the OCR output.

* Past papers stay under data/raw/past_papers/ (the fetch location).
* Model papers are copied to data/raw/model_papers/ (a separate subdirectory) and indexed with
  doc_type 'model_paper'. Their local_path carries that prefix.
* Answer keys are indexed as past papers (they are board-published documents).
* Subject is taken from the manifest, or identified from the OCR text (see extract_past_papers).

Writes to DATABASE_URL. Point it at a scratch database; dev.db is not touched by this script
unless the owner explicitly runs it there after the Phase G sign-off.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from extract_past_papers import detect_subject, legal_text_reason, load_manifest, passage_from_ocr  # noqa: E402
import pymupdf  # noqa: E402  (PyMuPDF; installed in backend/.venv)

MODEL_DIR = ROOT / "data" / "raw" / "model_papers"


def build_rows(manifest: Path) -> list[dict]:
    rows = []
    # Legal text is recorded (excluded, never searched) so the record shows it was fetched and left out.
    for r in [json.loads(l) for l in manifest.read_text(encoding="utf-8").splitlines() if l.strip()]:
        if r.get("status") == "fetched" and legal_text_reason(r):
            rows.append({"sha256": r["sha256"], "local_path": r["local_path"], "board": r["board"],
                         "class": None, "subject": None, "year": r.get("year"), "session": None,
                         "source_url": r.get("source_url"), "pages": 0, "doc_type": "past_paper",
                         "excluded": legal_text_reason(r)})
    for r in load_manifest(manifest):
        local = r["local_path"]                     # relative to data/, e.g. raw/past_papers/x.pdf
        doc_type = "model_paper" if r.get("doc_type") == "model_paper" else "past_paper"
        if doc_type == "model_paper":
            src = ROOT / "data" / local
            MODEL_DIR.mkdir(parents=True, exist_ok=True)
            dst = MODEL_DIR / Path(local).name
            if src.exists() and not dst.exists():
                shutil.copy2(src, dst)
            local = f"raw/model_papers/{Path(local).name}"
        pdf = ROOT / "data" / local
        pages = 0
        if pdf.exists():
            with pymupdf.open(pdf) as doc:
                pages = doc.page_count
        subject = r.get("subject")
        if not subject:
            text, _ = passage_from_ocr(r["sha256"])
            subject = detect_subject(text)
        rows.append({"sha256": r["sha256"], "local_path": local, "board": r["board"], "class": r.get("class"),
                     "subject": subject, "year": r.get("year"), "session": r.get("session"),
                     "source_url": r.get("source_url"), "pages": pages, "doc_type": doc_type,
                     "excluded": None})
    return rows


def main() -> int:
    import os
    from app.database import SessionLocal  # noqa: E402
    from app.pdf_library import index_documents, stats  # noqa: E402

    url = os.getenv("DATABASE_URL", "")
    if not url or "dev.db" in url:
        print("refusing: set DATABASE_URL to a scratch database (dev.db is not touched by this script)", file=sys.stderr)
        return 2
    rows = build_rows(ROOT / "data" / "raw" / "past_papers_manifest.jsonl")
    with SessionLocal() as db:
        result = index_documents(db, rows)
        s = stats(db)
    out = ROOT / "docs" / "evidence" / "pdf_library"
    out.mkdir(parents=True, exist_ok=True)
    (out / "index_run.json").write_text(json.dumps({"result": result, "stats": s, "rows": len(rows)},
                                                   ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"result": result, "stats": s}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
