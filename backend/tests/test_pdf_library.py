"""Phase C: PDF library indexing, search and serving. Self-contained: fixtures build their own PDF and OCR output."""
import hashlib
import json
import uuid

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app import pdf_library
from app.config import TEACHER_EMAIL, TEACHER_PASSWORD
from app.database import SessionLocal
from app.main import app
from app.models import PdfFile


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def teacher(client):
    r = client.post("/api/auth/login", json={"email": TEACHER_EMAIL, "password": TEACHER_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_library(tmp_path, monkeypatch, *, token, excluded=False, board="BISE Multan"):
    """One PDF + one OCR file: page 1 Urdu, page 2 English, page 3 'text unavailable'."""
    base = tmp_path / uuid.uuid4().hex[:8]
    root = base / "lib"
    ocr = base / "ocr"
    (root / "raw").mkdir(parents=True)
    ocr.mkdir()
    sha = hashlib.sha256(uuid.uuid4().bytes).hexdigest()
    pdf = pymupdf.open()
    for _ in range(3):
        pdf.new_page()
    local = f"raw/{sha[:8]}.pdf"
    pdf.save(str(root / local))
    pages = [
        {"page_no": 1, "status": "ok", "text": f"تیسرا سوال نیوٹن کا پہلا قانون {token}", "conf": 84.0, "source": "ocr"},
        {"page_no": 2, "status": "ok", "text": f"Newton's first law of motion {token}", "conf": 88.0, "source": "ocr"},
        {"page_no": 3, "status": "text_unavailable", "text": None, "conf": 31.0, "source": "ocr"},
    ]
    (ocr / f"{sha[:8]}.json").write_text(json.dumps({"sha256": sha, "pages": pages}, ensure_ascii=False))
    row = {"sha256": sha, "local_path": local, "board": board, "class": 9, "subject": "Physics",
           "year": 2025, "session": "Annual", "source_url": "https://web.bisemultan.edu.pk/x.pdf",
           "pages": 3, "excluded": "not a past paper: test" if excluded else None}
    monkeypatch.setattr(pdf_library, "PDF_LIBRARY_ROOT", root)
    with SessionLocal() as db:
        pdf_library.index_documents(db, [row], ocr_dir=ocr)
        doc = db.query(PdfFile).filter(PdfFile.sha256 == sha).one()
        doc_id = doc.id
    return sha, doc_id


def test_library_search_urdu_and_english_with_snippets(client, teacher, tmp_path, monkeypatch):
    token = f"tok{uuid.uuid4().hex[:10]}"
    _, doc_id = _make_library(tmp_path, monkeypatch, token=token)
    r = client.get("/api/library/search", params={"q": "نیوٹن"}, headers=teacher)
    assert r.status_code == 200, r.text
    hit = next(x for x in r.json()["results"] if x["pdf_file_id"] == doc_id)
    assert hit["page_no"] == 1 and "<mark>نیوٹن</mark>" in hit["snippet"]
    assert hit["pdf_url"] == f"/api/library/files/{doc_id}/pdf"       # results link to the ORIGINAL PDF
    assert hit["source_url"].startswith("https://web.bisemultan.edu.pk")
    r2 = client.get("/api/library/search", params={"q": f"Newton {token}", "class_level": 9, "year": 2025},
                    headers=teacher)
    assert any(x["pdf_file_id"] == doc_id and x["page_no"] == 2 for x in r2.json()["results"])


def test_text_unavailable_pages_are_not_indexed(client, teacher, tmp_path, monkeypatch):
    token = f"gone{uuid.uuid4().hex[:10]}"
    sha, doc_id = _make_library(tmp_path, monkeypatch, token=token)
    with SessionLocal() as db:
        from app.models import PdfPage
        bad = db.query(PdfPage).filter(PdfPage.pdf_file_id == doc_id, PdfPage.page_no == 3).one()
        assert bad.status == "text_unavailable" and bad.text is None   # garbage is not stored
    # page 3 has no text, so a term that exists only there cannot be found
    r = client.get("/api/library/search", params={"q": "zzz" + token}, headers=teacher)
    assert r.json()["total"] == 0
    stats = client.get("/api/library/stats", headers=teacher).json()
    assert stats["pages_text_unavailable"] >= 1


def test_original_pdf_is_served_and_excluded_docs_are_not(client, teacher, tmp_path, monkeypatch):
    token = f"pdf{uuid.uuid4().hex[:10]}"
    _, doc_id = _make_library(tmp_path, monkeypatch, token=token)
    r = client.get(f"/api/library/files/{doc_id}/pdf", headers=teacher)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content[:4] == b"%PDF"
    _, legal_id = _make_library(tmp_path, monkeypatch, token=token + "legal", excluded=True)
    assert client.get(f"/api/library/files/{legal_id}/pdf", headers=teacher).status_code == 404
    assert client.get(f"/api/library/files/{legal_id}", headers=teacher).status_code == 404


def test_pdf_route_refuses_paths_outside_the_library(client, teacher, tmp_path, monkeypatch):
    root = tmp_path / "lib"
    root.mkdir()
    (tmp_path / "secret.pdf").write_bytes(b"%PDF-1.4 secret")
    sha = hashlib.sha256(uuid.uuid4().bytes).hexdigest()
    monkeypatch.setattr(pdf_library, "PDF_LIBRARY_ROOT", root)
    with SessionLocal() as db:
        doc = PdfFile(sha256=sha, local_path="../secret.pdf", board="BISE Multan", doc_type="past_paper",
                      page_count=0)
        db.add(doc)
        db.commit()
        doc_id = doc.id
    assert client.get(f"/api/library/files/{doc_id}/pdf", headers=teacher).status_code == 404


def test_reindexing_does_not_duplicate(tmp_path, monkeypatch):
    token = f"again{uuid.uuid4().hex[:8]}"
    sha, _ = _make_library(tmp_path, monkeypatch, token=token)
    with SessionLocal() as db:
        row = {"sha256": sha, "local_path": "raw/x.pdf", "board": "BISE Multan", "pages": 3}
        result = pdf_library.index_documents(db, [row], ocr_dir=tmp_path / "ocr")
    assert result["documents_added"] == 0 and result["already_indexed"] == 1
