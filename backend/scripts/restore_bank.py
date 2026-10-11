"""Restore the question bank from a bank export (MEGA production turn Phase 8).

Works on SQLite and PostgreSQL. Matches rows by `code` (unique). Usage through the wrapper:
    scripts/restore_bank.sh --bank exports/bank_<stamp>.json [--database-url URL] [--dry-run] [--replace]

Modes
* Default (insert only): a bank row whose code is absent is inserted with its options. A row that already
  exists is left exactly as it is. Nothing is updated, nothing is deleted or archived.
* --replace: the live bank is made to match the export. Differing rows are updated (each change audited with
  before/after values). Rows absent from the export are ARCHIVED, never hard-deleted (standing directive:
  archive only). Every change writes an audit row.
* --dry-run: prints what would happen, changes nothing.

Safety
* Before any write, the current bank is exported to backups/ (a logical backup that works on both
  databases), and a SQLite file is copied too. The backup path is printed.
* The target schema must be at the newest migration (alembic_version), or the restore refuses.
* A write to backend/dev.db is refused unless PAPERDESK_ALLOW_DEV_DB_IMPORT=1 is set (owner sign-off).
* One audit row per run (actor, mode, counts, bank sha256), plus one per changed row under --replace.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # backend/
sys.path.insert(0, str(HERE))

import sqlalchemy as sa  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db_url import normalize_database_url  # noqa: E402
from app.models import AuditLog, Question, QuestionOption, School  # noqa: E402

FORMAT = "paperdesk-bank/1"
COLUMNS = [c for c in Question.__table__.columns.keys() if c != "id"]
DIFF_IGNORE = {"updated_at", "ingested_at"}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _is_dev_db(url: str) -> bool:
    if not url.startswith("sqlite"):
        return False
    try:
        return Path(make_url(url).database or "").resolve() == (HERE / "dev.db").resolve()
    except Exception:  # noqa: BLE001
        return False


def _coerce(col, value):
    """JSON strings in the export become datetimes/dates for DateTime/Date columns."""
    if value is None:
        return None
    t = col.type.__class__.__name__
    if t in ("DateTime", "TIMESTAMP") and isinstance(value, str):
        return datetime.fromisoformat(value)
    if t == "Date" and isinstance(value, str):
        return date.fromisoformat(value)
    return value


def _head(conn) -> str | None:
    try:
        return conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:  # noqa: BLE001
        return None


def _expected_head() -> str:
    from app.startup_guard import expected_schema_head
    return expected_schema_head()


def _write_backup(engine, database_url: str, backup_dir: Path, stamp: str) -> list[str]:
    """Logical backup: the current bank as a bank export, plus a file copy for SQLite."""
    from export_bank import export as export_bank  # noqa: E402  (same scripts directory)

    backup_dir.mkdir(parents=True, exist_ok=True)
    written = []
    res = export_bank(database_url, backup_dir, f"pre-restore-{stamp}")
    written.append(res["bank"])
    if database_url.startswith("sqlite"):
        src = Path(make_url(database_url).database)
        if src.exists():
            dst = backup_dir / f"pre-restore-{stamp}-{src.name}"
            shutil.copy2(src, dst)
            written.append(str(dst))
    return written


def run(bank_path: Path, database_url: str, *, dry_run: bool, replace: bool, actor: str,
        backup_dir: Path, force_large_archive: bool = False) -> dict:
    doc = json.loads(bank_path.read_text(encoding="utf-8"))
    if doc.get("format") != FORMAT:
        raise SystemExit(f"not a bank export: format={doc.get('format')!r}")
    rows = doc["questions"]
    bank_sha = _sha(bank_path)
    codes = [r["code"] for r in rows]
    if len(set(codes)) != len(codes):
        raise SystemExit("the export has duplicate codes; refusing to restore")

    database_url = normalize_database_url(database_url, app_env=os.getenv("APP_ENV", "development"))
    if _is_dev_db(database_url) and os.getenv("PAPERDESK_ALLOW_DEV_DB_IMPORT") != "1":
        raise SystemExit("refusing to write backend/dev.db: importing into dev.db needs owner sign-off. "
                         "Set PAPERDESK_ALLOW_DEV_DB_IMPORT=1 only after that sign-off.")

    engine = create_engine(database_url, future=True)
    head = _expected_head()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    summary = {"mode": "replace" if replace else "insert_only", "dry_run": dry_run,
               "bank": str(bank_path), "bank_sha256": bank_sha, "database": make_url(database_url)
               .render_as_string(hide_password=True), "inserted": 0, "already_present": 0,
               "updated": 0, "archived": 0, "options_written": 0, "school_missing_skipped": 0,
               "backups": []}

    with engine.connect() as conn:
        current = _head(conn)
    if current != head:
        raise SystemExit(f"schema is at {current!r}; this code needs {head!r}. Run alembic upgrade head first.")

    if replace:
        with Session(engine) as probe:
            live = [c for (c, st) in probe.execute(select(Question.code, Question.status)).all()
                    if st != "archived"]
        would_archive = len(set(live) - set(codes))
        summary["would_archive"] = would_archive
        if would_archive > max(50, 0.2 * len(live)) and not force_large_archive:
            raise SystemExit(f"--replace would archive {would_archive} of {len(live)} live rows. That looks like a "
                             "truncated bank file. Re-run with --force-large-archive if this is intended.")

    if not dry_run:
        summary["backups"] = _write_backup(engine, database_url, backup_dir, stamp)

    with Session(engine) as db:
        schools = {s.slug: s.id for s in db.execute(select(School)).scalars()}
        existing = {q.code: q for q in db.execute(select(Question)).scalars()}
        now = datetime.now(timezone.utc)
        inserted_codes: list[str] = []
        changed: list[dict] = []

        for r in rows:
            slug = r.get("school_slug")
            school_id = None
            if slug:
                school_id = schools.get(slug)
                if school_id is None:
                    summary["school_missing_skipped"] += 1
                    continue

            if r["code"] in existing:
                summary["already_present"] += 1
                if replace:
                    q = existing[r["code"]]
                    diff = {}
                    for c in COLUMNS:
                        if c in DIFF_IGNORE:
                            continue
                        new = _coerce(Question.__table__.c[c], r.get(c)) if c != "school_id" else school_id
                        if c == "tags" and isinstance(new, str):
                            new = json.loads(new)
                        old = getattr(q, c)
                        if (old or None) != (new or None):
                            diff[c] = {"before": old if not isinstance(old, (datetime, date)) else old.isoformat(),
                                       "after": new if not isinstance(new, (datetime, date)) else new.isoformat()}
                    if diff:
                        changed.append({"id": q.id, "code": q.code, "diff": diff})
                        if not dry_run:
                            for c, v in diff.items():
                                setattr(q, c, _coerce(Question.__table__.c[c], r.get(c)) if c != "school_id" else school_id)
                            summary["updated"] += 1
                continue

            if dry_run:
                summary["inserted"] += 1
                summary["options_written"] += len(r.get("options") or [])
                continue
            params = {c: _coerce(Question.__table__.c[c], r.get(c)) for c in COLUMNS if c in r}
            params["school_id"] = school_id
            q = Question(**params)
            q.options = [QuestionOption(label=o["label"], text=o["text"], is_correct=bool(o["is_correct"]),
                                        sort_order=int(o["sort_order"])) for o in r.get("options") or []]
            db.add(q)
            db.flush()
            inserted_codes.append(q.code)
            summary["inserted"] += 1
            summary["options_written"] += len(q.options)
            existing[q.code] = q

        if replace:
            wanted = set(codes)
            for code, q in existing.items():
                if code in wanted or q.status == "archived":
                    continue
                if dry_run:
                    summary["archived"] += 1
                    continue
                before = q.status
                q.status = "archived"
                q.archived_at = now
                q.updated_at = now
                summary["archived"] += 1
                db.add(AuditLog(school_id=None, actor_email=actor, action="bank.restore.archive",
                                entity="question", entity_id=str(q.id),
                                detail={"code": code, "old_status": before, "new_status": "archived",
                                        "reason": "absent from bank export (--replace)", "bank_sha256": bank_sha},
                                created_at=now))
            for ch in changed:
                db.add(AuditLog(school_id=None, actor_email=actor, action="bank.restore.update",
                                entity="question", entity_id=str(ch["id"]),
                                detail={"code": ch["code"], "diff": ch["diff"], "bank_sha256": bank_sha},
                                created_at=now))

        if not dry_run:
            db.add(AuditLog(school_id=None, actor_email=actor, action="bank.restore", entity="bank",
                            entity_id=None,
                            detail={"mode": summary["mode"], "bank_sha256": bank_sha, "inserted": summary["inserted"],
                                    "already_present": summary["already_present"], "updated": summary["updated"],
                                    "archived": summary["archived"], "options_written": summary["options_written"],
                                    "school_missing_skipped": summary["school_missing_skipped"],
                                    "inserted_codes": inserted_codes[:5000],
                                    "inserted_codes_total": len(inserted_codes), "at": now.isoformat()},
                            created_at=now))
            db.commit()
        else:
            db.rollback()
    summary["changed_rows_preview"] = changed[:20] if replace else []
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bank", required=True, help="bank_<stamp>.json from scripts/export_bank.py")
    ap.add_argument("--database-url", default=os.getenv("ALEMBIC_DATABASE_URL") or os.getenv("DATABASE_URL") or f"sqlite:///{HERE / 'dev.db'}")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--replace", action="store_true", help="update differing rows and archive rows absent from the bank")
    ap.add_argument("--force-large-archive", action="store_true",
                    help="allow --replace to archive more than 20%% of live rows (a guard against truncated files)")
    ap.add_argument("--actor", default="system:restore_bank")
    ap.add_argument("--backup-dir", default=str(HERE.parent / "backups"))
    a = ap.parse_args()
    if not a.database_url:
        ap.error("set --database-url or DATABASE_URL")
    out = run(Path(a.bank), a.database_url, dry_run=a.dry_run, replace=a.replace, actor=a.actor,
              backup_dir=Path(a.backup_dir), force_large_archive=a.force_large_archive)
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
