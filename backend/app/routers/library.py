"""PDF library (Phase C): search the indexed board papers and open the original PDF."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app import pdf_library
from app.database import get_db
from app.models import PdfFile
from app.security import require_member
from app.tenancy import TenantScope

router = APIRouter(prefix="/api/library", tags=["library"])


@router.get("/search")
def library_search(
    q: str = Query(..., min_length=1, max_length=200),
    class_level: int | None = Query(None, ge=9, le=12),
    subject: str | None = Query(None, max_length=80),
    board: str | None = Query(None, max_length=60),
    year: int | None = Query(None, ge=1990, le=2100),
    doc_type: str | None = Query(None, pattern="^(past_paper|model_paper)$"),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    scope: TenantScope = Depends(require_member),
    db: Session = Depends(get_db),
):
    """Urdu or English. Each hit: page number, snippet, and a link to the ORIGINAL PDF."""
    return pdf_library.search(db, q, class_level=class_level, subject=subject, board=board,
                              year=year, doc_type=doc_type, limit=limit, offset=offset)


@router.get("/stats")
def library_stats(scope: TenantScope = Depends(require_member), db: Session = Depends(get_db)):
    return pdf_library.stats(db)


def _doc_or_404(db: Session, file_id: int) -> PdfFile:
    doc = db.get(PdfFile, file_id)
    if doc is None or doc.excluded_reason:
        raise HTTPException(404, "No such document in the library")
    return doc


@router.get("/files/{file_id}")
def library_file(file_id: int, scope: TenantScope = Depends(require_member), db: Session = Depends(get_db)):
    doc = _doc_or_404(db, file_id)
    return {"id": doc.id, "board": doc.board, "class_level": doc.class_level, "subject": doc.subject,
            "year": doc.year, "session": doc.session, "doc_type": doc.doc_type, "page_count": doc.page_count,
            "pages_unavailable": doc.pages_unavailable, "source_url": doc.source_url,
            "pdf_url": f"/api/library/files/{doc.id}/pdf"}


@router.get("/files/{file_id}/pdf")
def library_file_pdf(file_id: int, scope: TenantScope = Depends(require_member), db: Session = Depends(get_db)):
    """The original PDF. Search results link here; the OCR text is never shown in place of it."""
    doc = _doc_or_404(db, file_id)
    try:
        path = pdf_library.resolve_pdf_path(doc)
    except ValueError:
        raise HTTPException(404, "No such document in the library")
    if not path.exists():
        raise HTTPException(404, "The PDF file is not present on this server")
    return FileResponse(path, media_type="application/pdf", filename=path.name)
