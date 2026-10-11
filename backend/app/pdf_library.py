"""Phase C: the PDF library. Index, search and serve the cleared board papers.

* Indexing reads the OCR output (data/ocr/pages/*.json) and the manifest index. A page with
  status 'text_unavailable' is stored with text NULL and is never searched. Nothing garbage
  is indexed.
* Search: SQLite uses an FTS5 table (created here, lazily). Other dialects use ILIKE on the
  page text. Both return a snippet, the page number, and a link to the ORIGINAL PDF.
* Serving: the original PDF is served only from inside PDF_LIBRARY_ROOT.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import PdfFile, PdfPage

PDF_LIBRARY_ROOT = Path(os.getenv("PDF_LIBRARY_ROOT", "/home/user/data"))
OCR_PAGES_DIR = Path(os.getenv("OCR_PAGES_DIR", "/home/user/data/ocr/pages"))
INDEX_PATH = Path(os.getenv("PDF_INDEX_PATH", "/home/user/data/raw/past_papers_index.json"))
#: Mean OCR word confidence below this, or no words, means 'text unavailable' (see scripts/ocr_past_papers.py).
CONF_THRESHOLD = 60.0
SNIPPET_CHARS = 90


def _now() -> datetime:
    return datetime.now(timezone.utc)


def doc_type_for(board: str) -> str:
    return "model_paper" if board == "BIEK" else "past_paper"


def index_documents(db: Session, index_rows: list[dict], ocr_dir: Path = OCR_PAGES_DIR) -> dict:
    """Add documents not yet indexed (keyed by sha256). Never rewrites an indexed document."""
    now = _now()
    added = skipped_existing = pages = unavailable = missing_ocr = 0
    known = set(db.execute(select(PdfFile.sha256)).scalars())
    ensure_fts(db)
    for row in index_rows:
        sha = row["sha256"]
        if sha in known:
            skipped_existing += 1
            continue
        doc = PdfFile(
            sha256=sha, source_url=row.get("source_url"), local_path=row["local_path"],
            board=row["board"], class_level=row.get("class"), subject=row.get("subject"),
            year=row.get("year"), session=row.get("session"), doc_type=row.get("doc_type") or doc_type_for(row["board"]),
            page_count=row.get("pages") or 0, excluded_reason=row.get("excluded"),
            indexed_at=now, created_at=now,
        )
        db.add(doc)
        db.flush()
        known.add(sha)
        added += 1
        if doc.excluded_reason:
            continue  # recorded for the record, never searched
        ocr_path = ocr_dir / f"{sha[:8]}.json"
        if not ocr_path.exists():
            missing_ocr += 1
            continue
        data = json.loads(ocr_path.read_text(encoding="utf-8"))
        doc.page_count = len(data["pages"])
        for p in data["pages"]:
            ok = p["status"] == "ok" and bool((p.get("text") or "").strip())
            row_p = PdfPage(pdf_file_id=doc.id, page_no=p["page_no"],
                            status="ok" if ok else "text_unavailable",
                            text=p["text"] if ok else None, conf=p.get("conf"),
                            text_source=p.get("source", "ocr"))
            db.add(row_p)
            db.flush()
            pages += 1
            if ok:
                _fts_insert(db, row_p.id, row_p.text)
            else:
                unavailable += 1
        doc.pages_unavailable = sum(1 for p in data["pages"] if p["status"] != "ok")
    db.commit()
    return {"documents_added": added, "already_indexed": skipped_existing, "pages_indexed": pages,
            "pages_unavailable": unavailable, "documents_missing_ocr": missing_ocr}


def is_sqlite(db: Session) -> bool:
    return db.get_bind().dialect.name == "sqlite"


def ensure_fts(db: Session) -> None:
    if not is_sqlite(db):
        return
    db.execute(text(
        "CREATE VIRTUAL TABLE IF NOT EXISTS pdf_pages_fts USING fts5("
        "text, pdf_page_id UNINDEXED, tokenize = 'unicode61 remove_diacritics 0')"))


def _fts_insert(db: Session, page_id: int, body: str) -> None:
    if is_sqlite(db):
        db.execute(text("INSERT INTO pdf_pages_fts(text, pdf_page_id) VALUES (:t, :i)"),
                   {"t": body, "i": page_id})


_TERM_RE = re.compile(r"[^\w\u0600-\u06FF]+")


def terms_of(q: str) -> list[str]:
    return [t for t in (_TERM_RE.sub(" ", q).split()) if t]


def _snippet_py(body: str, terms: list[str]) -> str:
    low = body.lower()
    pos = min((low.find(t.lower()) for t in terms if low.find(t.lower()) >= 0), default=0)
    start = max(0, pos - SNIPPET_CHARS // 2)
    out = body[start:start + SNIPPET_CHARS * 2].replace("\n", " ")
    for t in terms:
        out = re.sub(re.escape(t), lambda m: f"<mark>{m.group(0)}</mark>", out, flags=re.I)
    return ("…" if start > 0 else "") + out + "…"


def _filters(doc_model, *, class_level, subject, board, year, doc_type):
    conds = []
    if class_level is not None:
        conds.append(doc_model.class_level == class_level)
    if subject:
        conds.append(doc_model.subject == subject)
    if board:
        conds.append(doc_model.board == board)
    if year is not None:
        conds.append(doc_model.year == year)
    if doc_type:
        conds.append(doc_model.doc_type == doc_type)
    return conds


def search(db: Session, q: str, *, class_level=None, subject=None, board=None, year=None,
           doc_type=None, limit: int = 25, offset: int = 0) -> dict:
    terms = terms_of(q)
    if not terms:
        return {"total": 0, "results": [], "query": q}
    filt = dict(class_level=class_level, subject=subject, board=board, year=year, doc_type=doc_type)
    if is_sqlite(db):
        ensure_fts(db)
        match = " AND ".join('"' + t.replace('"', '""') + '"' for t in terms)
        where_extra = []
        params: dict = {"m": match, "l": limit, "o": offset}
        if class_level is not None:
            where_extra.append("f.class_level = :cl"); params["cl"] = class_level
        if subject:
            where_extra.append("f.subject = :sj"); params["sj"] = subject
        if board:
            where_extra.append("f.board = :bd"); params["bd"] = board
        if year is not None:
            where_extra.append("f.year = :yr"); params["yr"] = year
        if doc_type:
            where_extra.append("f.doc_type = :dt"); params["dt"] = doc_type
        extra = (" AND " + " AND ".join(where_extra)) if where_extra else ""
        base = (" FROM pdf_pages_fts JOIN pdf_pages p ON p.id = pdf_pages_fts.pdf_page_id"
                " JOIN pdf_files f ON f.id = p.pdf_file_id"
                " WHERE pdf_pages_fts MATCH :m" + extra)
        total = db.execute(text("SELECT COUNT(*)" + base), params).scalar_one()
        rows = db.execute(text(
            "SELECT p.id AS page_id, p.pdf_file_id, p.page_no, p.text, "
            "snippet(pdf_pages_fts, 0, '<mark>', '</mark>', '…', 14) AS snip" + base +
            " ORDER BY bm25(pdf_pages_fts) LIMIT :l OFFSET :o"), params).mappings().all()
        hits = [{"pdf_file_id": r["pdf_file_id"], "page_no": r["page_no"], "snippet": r["snip"]}
                for r in rows]
    else:
        conds = [PdfPage.status == "ok"] + [PdfPage.text.ilike(f"%{t}%") for t in terms]
        base = (select(PdfPage.pdf_file_id, PdfPage.page_no, PdfPage.text)
                .join(PdfFile, PdfFile.id == PdfPage.pdf_file_id)
                .where(*conds, *_filters(PdfFile, **filt)))
        total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
        rows = db.execute(base.order_by(PdfPage.pdf_file_id, PdfPage.page_no)
                          .limit(limit).offset(offset)).all()
        hits = [{"pdf_file_id": r[0], "page_no": r[1], "snippet": _snippet_py(r[2], terms)} for r in rows]
    files = {f.id: f for f in db.execute(select(PdfFile).where(
        PdfFile.id.in_({h["pdf_file_id"] for h in hits}))).scalars()} if hits else {}
    results = []
    for h in hits:
        f = files[h["pdf_file_id"]]
        results.append({
            "pdf_file_id": f.id, "page_no": h["page_no"], "snippet": h["snippet"],
            "board": f.board, "class_level": f.class_level, "subject": f.subject, "year": f.year,
            "session": f.session, "doc_type": f.doc_type, "source_url": f.source_url,
            "pdf_url": f"/api/library/files/{f.id}/pdf",
        })
    return {"total": int(total), "results": results, "query": q}


def stats(db: Session) -> dict:
    docs = db.execute(select(func.count(PdfFile.id))).scalar_one()
    excluded = db.execute(select(func.count(PdfFile.id)).where(PdfFile.excluded_reason.is_not(None))).scalar_one()
    pages_ok = db.execute(select(func.count(PdfPage.id)).where(PdfPage.status == "ok")).scalar_one()
    pages_bad = db.execute(select(func.count(PdfPage.id)).where(PdfPage.status != "ok")).scalar_one()
    by_board = dict(db.execute(select(PdfFile.board, func.count(PdfFile.id))
                               .where(PdfFile.excluded_reason.is_(None)).group_by(PdfFile.board)).all())
    return {"documents": int(docs), "excluded_documents": int(excluded),
            "searchable_documents": int(docs - excluded), "pages_searchable": int(pages_ok),
            "pages_text_unavailable": int(pages_bad), "documents_by_board": by_board,
            "search_engine": "sqlite_fts5" if is_sqlite(db) else "ilike"}


def resolve_pdf_path(doc: PdfFile) -> Path:
    root = PDF_LIBRARY_ROOT.resolve()
    path = (root / doc.local_path).resolve()
    if not path.is_relative_to(root):
        raise ValueError("path escapes the library root")
    return path
