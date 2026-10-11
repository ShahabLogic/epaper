"""Question import API — CSV / XLSX upload with column mapping and a preview gate.

The flow the UI implements, and the only flow this router allows:

    GET  /api/questions/import/template   → the CSV template (one example per item type)
    POST /api/questions/import/preview     → parse + map + validate, WRITE NOTHING
    POST /api/questions/import/commit      → re-validate, then insert the valid rows

`commit` re-reads and re-validates the uploaded file rather than trusting anything the
browser posted back, so the preview the teacher approved and the rows that land in the
database are the product of the same code path.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import imports as imp
from app.database import get_db
from app.invitations import audit
from app.models import Question, QuestionOption, User
from app.repository import QuestionRepository
from app.security import require_teacher
from app.tenancy import TenantScope

router = APIRouter(prefix="/api/questions/import", tags=["import"])

MAX_BYTES = 4 * 1024 * 1024  # a school's question file is never bigger than this


def _read_upload(file: UploadFile) -> list[list[str]]:
    data = file.file.read()
    if not data:
        raise HTTPException(400, "The file is empty")
    if len(data) > MAX_BYTES:
        raise HTTPException(
            413, f"File is larger than {MAX_BYTES // (1024 * 1024)} MB — split it into parts"
        )
    try:
        return imp.read_table(file.filename or "", data)
    except imp.ImportError_ as exc:
        raise HTTPException(400, str(exc)) from exc


def _existing_stems(scope: TenantScope, db: Session) -> set[str]:
    """Fingerprints of what this school can already see — used for duplicate warnings."""
    rows = db.execute(
        QuestionRepository.visible_to(scope).with_only_columns(Question.stem_ur, Question.stem_en)
    ).all()
    out = set()
    for ur, en in rows:
        text = ur or en or ""
        if not text:
            continue
        out.add(
            hashlib.sha1(re.sub(r"\s+", " ", text).casefold().encode("utf-8")).hexdigest()
        )
    return out


@router.get("/template")
def download_template(scope: TenantScope = Depends(require_teacher)):
    """The CSV template: one filled example row per item type."""
    return Response(
        content=imp.template_csv(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="paperdesk-question-template.csv"'},
    )


@router.get("/fields")
def list_fields(scope: TenantScope = Depends(require_teacher)):
    """What the mapping UI offers, in order."""
    return {"fields": imp.FIELD_SPECS}


@router.post("/preview")
def preview(
    file: UploadFile = File(...),
    mapping: str | None = Form(default=None),
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Parse, suggest a mapping, validate every row. Nothing is written."""
    rows = _read_upload(file)
    columns = imp.detect_columns(rows)

    mapping_dict: dict[str, str] = {}
    if mapping:
        try:
            mapping_dict = json.loads(mapping)
        except ValueError as exc:
            raise HTTPException(400, "mapping must be a JSON object") from exc
        if not isinstance(mapping_dict, dict):
            raise HTTPException(400, "mapping must be a JSON object")
    suggested = imp.suggest_mapping(columns)
    effective = {**suggested, **mapping_dict}  # the teacher's choices win

    try:
        validated, summary = imp.validate_rows(
            rows, effective, columns=columns, existing_stems=_existing_stems(scope, db)
        )
    except imp.ImportError_ as exc:
        raise HTTPException(400, str(exc)) from exc

    return {
        "filename": file.filename,
        "columns": columns,
        "suggested_mapping": suggested,
        "mapping": effective,
        "fields": imp.FIELD_SPECS,
        "template_url": "/api/questions/import/template",
        "rows": [
            {
                "row_no": r["row_no"],
                "values": r["values"],
                "errors": r["errors"],
                "warnings": r["warnings"],
                "ok": not r["errors"],
            }
            for r in validated
        ],
        "summary": summary,
    }


@router.post("/commit")
def commit(
    file: UploadFile = File(...),
    mapping: str = Form(...),
    confirm: bool = Form(default=False),
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Insert the valid rows — and only after an explicit confirmation."""
    if not confirm:
        raise HTTPException(400, "Nothing was imported: confirm the preview first.")

    rows = _read_upload(file)
    columns = imp.detect_columns(rows)

    try:
        mapping_dict = json.loads(mapping)
    except ValueError as exc:
        raise HTTPException(400, "mapping must be a JSON object") from exc

    validated, summary = imp.validate_rows(
        rows, mapping_dict, columns=columns, existing_stems=_existing_stems(scope, db)
    )
    if summary["unmapped_required_fields"]:
        raise HTTPException(
            400,
            "These required fields are not mapped: "
            + ", ".join(summary["unmapped_required_fields"]),
        )
    if summary["invalid"]:
        # the file changed since the preview, or the mapping lost a field
        raise HTTPException(
            400,
            {
                "message": "Some rows are still invalid — nothing was imported.",
                "invalid_rows": [
                    {"row_no": r["row_no"], "errors": r["errors"]}
                    for r in validated if r["errors"]
                ],
            },
        )
    if not summary["valid"]:
        raise HTTPException(400, "No valid rows to import.")

    school_name = scope.school_name

    # code sequence: IMP-<school>-<n>, counted per school so two schools never collide
    base = db.execute(
        select(func.count()).select_from(Question).where(Question.school_id == scope.school_id)
    ).scalar_one()
    created: list[str] = []

    for i, row in enumerate([r for r in validated if r["prepared"]], start=1):
        code = f"IMP-{scope.school_id}-{int(base) + i}"
        if db.execute(select(Question.id).where(Question.code == code)).first():
            code = f"IMP-{scope.school_id}-{int(base) + i}-{datetime.now().strftime('%H%M%S')}"
        values = imp.prepare_insert(
            row, code=code, school_id=scope.school_id,
            school_name=school_name, user_email=f"user:{scope.user_id}",
        )
        options = values.pop("options")
        q = Question(**values)
        for i2, opt in enumerate(options):
            q.options.append(
                QuestionOption(
                    label=opt["label"], text=opt["text"],
                    is_correct=bool(opt["is_correct"]), sort_order=i2,
                )
            )
        db.add(q)
        created.append(code)

    audit(
        db, action="questions.imported", school_id=scope.school_id,
        actor=db.get(User, scope.user_id), entity="question",
        entity_id=",".join(created[:5]),
        detail={"count": len(created), "file": file.filename},
    )
    db.commit()

    return {
        "imported": len(created),
        "codes": created,
        "warnings": summary["warnings"],
        "source_type": "teacher_imported",
        "school_id": scope.school_id,
    }


@router.get("/recent")
def recent_imports(
    limit: int = 20,
    scope: TenantScope = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """The last few imports by this school — so a teacher can see what landed."""
    rows = db.execute(
        select(Question)
        .where(Question.school_id == scope.school_id, Question.source_type == "teacher_imported")
        .order_by(Question.id.desc())
        .limit(max(1, min(limit, 100)))
    ).scalars().all()
    # touch a datetime so the response is comparable and import-time is visible
    return {
        "count": len(rows),
        "items": [
            {
                "code": q.code,
                "class_level": q.class_level,
                "subject": q.subject,
                "chapter_no": q.chapter_no,
                "item_type": q.item_type,
                "marks": q.marks,
                "stem": q.stem_ur or q.stem_en,
                "ingested_at": q.ingested_at,
            }
            for q in rows
        ],
    }
