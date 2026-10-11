"""Phase D: saved bank searches. 'personal' is visible to its owner; 'school' to the whole school.

A saved search stores only filter values, never results. Running one goes through the same
filter builder as /api/questions/page, so a saved search and the bank page always agree.
Archive, never delete (the no-hard-delete rule).
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ROLE_SCHOOL_ADMIN, ROLE_TEACHER, SavedSearch
from app.repository import QuestionRepository
from app.security import require_member
from app.tenancy import TenantScope

router = APIRouter(prefix="/api/saved-searches", tags=["saved-searches"])

ALLOWED_FILTERS = {
    "class_level", "subject", "chapter_no", "item_type", "bloom_level", "slo_code", "ownership",
    "include_archived", "include_past", "include_model", "marks", "item_types", "source_types", "board", "year", "topic",
}


class SavedSearchIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scope: str = Field(pattern="^(personal|school)$")
    filters: dict = Field(default_factory=dict)


def _out(s: SavedSearch) -> dict:
    return {"id": s.id, "name": s.name, "scope": s.scope, "filters": s.filters,
            "owner_user_id": s.owner_user_id, "created_at": s.created_at.isoformat() if s.created_at else None,
            "archived_at": s.archived_at.isoformat() if s.archived_at else None}


def _visible(db: Session, scope: TenantScope, include_archived: bool = False):
    stmt = select(SavedSearch).where(
        SavedSearch.school_id == scope.school_id,
        (SavedSearch.scope == "school") | (SavedSearch.owner_user_id == scope.user_id),
    )
    if not include_archived:
        stmt = stmt.where(SavedSearch.archived_at.is_(None))
    return db.execute(stmt.order_by(SavedSearch.id)).scalars().all()


def _get_visible(db: Session, scope: TenantScope, search_id: int) -> SavedSearch:
    s = db.get(SavedSearch, search_id)
    if s is None or s.school_id != scope.school_id or (
            s.scope == "personal" and s.owner_user_id != scope.user_id):
        raise HTTPException(404, "No such saved search")
    return s


@router.post("", status_code=201)
def create_saved_search(body: SavedSearchIn, scope: TenantScope = Depends(require_member),
                        db: Session = Depends(get_db)):
    if body.scope == "school":
        scope.require(ROLE_SCHOOL_ADMIN, ROLE_TEACHER)   # students keep personal searches only
    unknown = set(body.filters) - ALLOWED_FILTERS
    if unknown:
        raise HTTPException(422, f"Unknown filter(s): {', '.join(sorted(unknown))}")
    s = SavedSearch(school_id=scope.school_id, owner_user_id=scope.user_id, name=body.name.strip(),
                    scope=body.scope, filters=body.filters, created_at=datetime.now(timezone.utc))
    db.add(s)
    db.commit()
    db.refresh(s)
    return _out(s)


@router.get("")
def list_saved_searches(include_archived: bool = Query(False), scope: TenantScope = Depends(require_member),
                        db: Session = Depends(get_db)):
    return [_out(s) for s in _visible(db, scope, include_archived)]


@router.get("/{search_id}/run")
def run_saved_search(search_id: int, offset: int = Query(0, ge=0), limit: int = Query(25, ge=1, le=100),
                     scope: TenantScope = Depends(require_member), db: Session = Depends(get_db)):
    s = _get_visible(db, scope, search_id)
    filters = {k: v for k, v in s.filters.items() if k in ALLOWED_FILTERS}
    total = QuestionRepository.count_filtered(scope, db, **filters)
    rows = QuestionRepository.list_questions(scope, db, limit=limit, offset=offset, **filters)
    return {"search": _out(s), "total": total, "offset": offset, "limit": limit,
            "codes": [q.code for q in rows]}


@router.post("/{search_id}/archive")
def archive_saved_search(search_id: int, scope: TenantScope = Depends(require_member),
                         db: Session = Depends(get_db)):
    s = _get_visible(db, scope, search_id)
    if s.scope == "school" and s.owner_user_id != scope.user_id:
        scope.require(ROLE_SCHOOL_ADMIN)
    if s.archived_at is None:
        s.archived_at = datetime.now(timezone.utc)
        db.commit()
    return _out(s)
