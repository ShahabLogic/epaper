"""Public licence record — `/licenses` in the UI, `/api/licenses` here.

Every generated paper links to this page from its "About This Paper" section, so it
must work with no account, no cookie and no query parameters. If a source's licence
requires attribution, the exact required wording is in `attribution_text`.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import licensing
from app.database import get_db

router = APIRouter(prefix="/api/licenses", tags=["licenses"])


@router.get("")
def list_licenses(db: Session = Depends(get_db)):
    """The whole registry: sources, licences, required attribution, and what we exclude."""
    return {
        "sources": licensing.registry(db),
        "excluded_sources": licensing.excluded_sources(),
        **licensing.registry_meta(),
    }


@router.get("/{key}")
def get_license(key: str, db: Session = Depends(get_db)):
    for row in licensing.registry(db):
        if row["key"] == key:
            return row
    raise HTTPException(404, f"No licence record for '{key}'")
