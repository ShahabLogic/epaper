"""Export the question bank to portable JSON. Read-only: the source database is never written.

Writes three files into --out-dir, all stamped with --stamp:
  bank_<stamp>.json      every question (all statuses) with its options, provenance and the audit
                         rows that name a question. Keyed by `code`, which is unique.
  licenses_<stamp>.json  one row per (dataset, licence, attribution) with counts by status.
  curriculum_<stamp>.json counts by class, subject, board, tier, source type and curriculum scope.

Works on SQLite and PostgreSQL (SQLAlchemy Core, no dialect SQL). Used by scripts/restore_bank.sh.

Usage:
  python scripts/export_bank.py --database-url sqlite:///path/dev.db --out-dir exports --stamp 20261011-094050
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from sqlalchemy import create_engine, func, select, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.models import AuditLog, Question, QuestionOption, School  # noqa: E402

FORMAT = "paperdesk-bank/1"
QUESTION_COLS = [c.name for c in Question.__table__.columns if c.name != "id"]


def _jsonable(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


def _redact(url: str) -> str:
    try:
        return make_url(url).render_as_string(hide_password=True)
    except Exception:  # pragma: no cover
        return "<unparseable>"


def _alembic_head(conn) -> str | None:
    try:
        return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:
        return None


def export(database_url: str, out_dir: Path, stamp: str) -> dict:
    engine = create_engine(database_url, future=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with engine.connect() as conn, Session(bind=conn) as db:
        head = _alembic_head(conn)
        schools = {s.id: s.slug for s in db.execute(select(School)).scalars()}
        questions = db.execute(select(Question).order_by(Question.id)).scalars().all()
        ids = [q.id for q in questions]
        options_by_q: dict[int, list] = defaultdict(list)
        if ids:
            for o in db.execute(select(QuestionOption).order_by(QuestionOption.question_id,
                                                                 QuestionOption.sort_order,
                                                                 QuestionOption.id)).scalars():
                options_by_q[o.question_id].append(o)
        audits = db.execute(select(AuditLog).where(AuditLog.entity.in_(["question", "questions"]))
                            .order_by(AuditLog.id)).scalars().all()
        audit_rows = [{"id": a.id, "action": a.action, "entity": a.entity, "entity_id": a.entity_id,
                       "actor_email": a.actor_email, "detail": a.detail,
                       "created_at": _jsonable(a.created_at)} for a in audits]

        rows = []
        for q in questions:
            d = {c: _jsonable(getattr(q, c)) for c in QUESTION_COLS}
            d["school_slug"] = schools.get(q.school_id) if q.school_id else None
            d.pop("school_id", None)
            d["legacy_id"] = q.id
            d["options"] = [{"label": o.label, "text": o.text, "is_correct": bool(o.is_correct),
                             "sort_order": o.sort_order} for o in options_by_q.get(q.id, [])]
            rows.append(d)

    status = Counter(r["status"] for r in rows)
    bank = {
        "format": FORMAT,
        "generated_at": generated,
        "source_database": _redact(database_url),
        "alembic_head": head,
        "counts": {"questions": len(rows), "options": sum(len(r["options"]) for r in rows),
                   "by_status": dict(sorted(status.items())), "audit_rows": len(audit_rows)},
        "key": "code",
        "notes": "Restore by code. school_id is not exported; school_slug is mapped on restore. "
                 "legacy_id is the source primary key and is informational only.",
        "questions": rows,
        "audit_log": audit_rows,
    }
    bank_path = out_dir / f"bank_{stamp}.json"
    _write(bank_path, bank)

    lic = defaultdict(lambda: {"count": 0, "by_status": Counter()})
    for r in rows:
        key = (r.get("source_dataset"), r.get("license"), r.get("license_url"),
               r.get("attribution_text"), r.get("upstream_source_name"), r.get("upstream_source_url"))
        lic[key]["count"] += 1
        lic[key]["by_status"][r["status"]] += 1
    lic_rows = [{"source_dataset": k[0], "license": k[1], "license_url": k[2], "attribution_text": k[3],
                 "upstream_source_name": k[4], "upstream_source_url": k[5], "count": v["count"],
                 "by_status": dict(v["by_status"])}
                for k, v in sorted(lic.items(), key=lambda kv: -kv[1]["count"])]
    licenses = {"format": FORMAT + "/licenses", "generated_at": generated, "alembic_head": head,
                "total_questions": len(rows), "rows": lic_rows}
    _write(out_dir / f"licenses_{stamp}.json", licenses)

    cur = Counter()
    for r in rows:
        tags = r.get("tags")
        if isinstance(tags, str):
            try:
                tags = json.loads(tags)
            except ValueError:
                tags = {}
        tags = tags or {}
        scope = tags.get("curriculum_scope") or ("pakistani" if r.get("board") else "unscoped")
        cur[(r.get("class_level"), r.get("subject"), r.get("board") or "", r.get("tier") or "",
             r.get("source_type") or "", scope, r["status"])] += 1
    cur_rows = [{"class_level": k[0], "subject": k[1], "board": k[2], "tier": k[3], "source_type": k[4],
                 "curriculum_scope": k[5], "status": k[6], "count": v}
                for k, v in sorted(cur.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]), kv[0][2]))]
    curriculum = {"format": FORMAT + "/curriculum", "generated_at": generated, "alembic_head": head,
                  "total_questions": len(rows), "rows": cur_rows}
    _write(out_dir / f"curriculum_{stamp}.json", curriculum)

    return {"bank": str(bank_path), "bank_sha256": _sha(bank_path), "counts": bank["counts"],
            "alembic_head": head, "licenses_rows": len(lic_rows), "curriculum_rows": len(cur_rows)}


def _write(path: Path, doc: dict) -> None:
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=False), encoding="utf-8")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database-url", required=True)
    ap.add_argument("--out-dir", default=str(HERE / "exports"))
    ap.add_argument("--stamp", default=datetime.now().strftime("%Y%m%d-%H%M%S"))
    a = ap.parse_args()
    result = export(a.database_url, Path(a.out_dir), a.stamp)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
