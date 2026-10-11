"""MEGA-TURN #5 Part B: bring the 1,431 pending drafts into the owner's database.

Revision ID: 0017_mt5_urdummlu_drafts
Revises: 0016_ustad_retag_source_note
Create Date: 2026-10-10

Copies the scratch validation bank's draft rows (1,410 MBZUAI/UrduMMLU + 21 AI-generated) into
`questions` as GLOBAL DRAFTS:

* status = 'draft', school_id = NULL. Nothing is approved here. Every row waits for a human in
  /super/review or /admin/review.
* Provenance is copied unchanged: source_dataset, source_url, license, license_url, attribution_text,
  upstream_source_name, upstream_source_url, source_type, tier, board, year, session, tags.
* Dedupe: a row is skipped when its code already exists, or when its stem_en or stem_ur equals the
  stem of an existing non-draft row (the 50 approved UrduMMLU rows carry stem_ur). Skips are counted.
* Excluded upstream sources (app/ingest_guard.py EXCLUDED_UPSTREAM_SOURCES) are skipped and counted.
  The list is copied here on purpose: a migration must not import application code that may change.
* `ai_generation_id` and `created_by_user_id` are set to NULL. They point at rows in the scratch
  database, which do not exist here.
* source_note = MARKER, so the downgrade can find exactly the rows this migration wrote.

Data: `migrations/data/0017_mt5_drafts.json` (exported from the scratch DB, status='draft' only).

Downgrade does NOT delete. It archives the marker rows that are still drafts (status='archived'),
which keeps the data and leaves the bank. Rows someone has already approved are not touched.
The upgrade after a downgrade restores archived marker rows to draft, so upgrade -> downgrade ->
upgrade ends in the same state.
"""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0017_mt5_urdummlu_drafts"
down_revision = "0016_ustad_retag_source_note"
branch_labels = None
depends_on = None

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "0017_mt5_drafts.json"
MARKER = "MT5-0017 import (draft from scratch validation bank)"
_EXCLUDED = ("Ustad 360",)   # keep in step with app/ingest_guard.py EXCLUDED_UPSTREAM_SOURCES
_KEY = re.compile(r"[^a-z0-9]")


def _excluded(name) -> bool:
    key = _KEY.sub("", (name or "").lower())
    return bool(key) and key in {_KEY.sub("", n.lower()) for n in _EXCLUDED}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _restore_marker_drafts(conn) -> int:
    """Undo a downgrade: marker rows that were archived by it go back to draft."""
    res = conn.execute(sa.text(
        "UPDATE questions SET status = 'draft', archived_at = NULL "
        "WHERE source_note = :m AND status = 'archived'"), {"m": MARKER})
    return int(res.rowcount or 0)


def upgrade() -> None:
    conn = op.get_bind()
    doc = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    columns = list(doc["columns"])

    restored = _restore_marker_drafts(conn)

    existing_codes = {r[0] for r in conn.execute(sa.text("SELECT code FROM questions"))}
    # UrduMMLU rows carry their stem in stem_ur (stem_en is NULL); AI rows carry stem_en. Compare both.
    existing_en = {r[0] for r in conn.execute(sa.text(
        "SELECT stem_en FROM questions WHERE status <> 'draft' AND stem_en IS NOT NULL"))}
    existing_ur = {r[0] for r in conn.execute(sa.text(
        "SELECT stem_ur FROM questions WHERE status <> 'draft' AND stem_ur IS NOT NULL"))}

    insert_cols = columns + ["school_id", "status", "ai_generation_id", "created_by_user_id",
                             "usage_count", "updated_at"]
    insert_cols = [c for c in insert_cols if c != "source_note"] + ["source_note"]
    stmt = sa.text(
        f"INSERT INTO questions ({', '.join(insert_cols)}) "
        f"VALUES ({', '.join(':' + c for c in insert_cols)})")

    inserted = skipped_dup = skipped_excluded = 0
    now = _now()
    batch = []
    for r in doc["rows"]:
        if (r["code"] in existing_codes
                or (r.get("stem_en") and r["stem_en"] in existing_en)
                or (r.get("stem_ur") and r["stem_ur"] in existing_ur)):
            skipped_dup += 1
            continue
        if _excluded(r.get("upstream_source_name")):
            skipped_excluded += 1
            continue
        params = {c: r.get(c) for c in columns}
        params.update({"school_id": None, "status": "draft", "ai_generation_id": None,
                       "created_by_user_id": None, "source_note": MARKER,
                       "usage_count": 0, "updated_at": now})
        batch.append(params)
        existing_codes.add(r["code"])
        if r.get("stem_en"):
            existing_en.add(r["stem_en"])
        if r.get("stem_ur"):
            existing_ur.add(r["stem_ur"])
        inserted += 1

    if batch:
        conn.execute(stmt, batch)

    print(f"[0017] restored {restored} archived marker drafts; inserted {inserted}; "
          f"skipped duplicates {skipped_dup}; skipped excluded upstream {skipped_excluded}")


def downgrade() -> None:
    res = op.get_bind().execute(sa.text(
        "UPDATE questions SET status = 'archived', archived_at = :now "
        "WHERE source_note = :m AND status = 'draft'"), {"m": MARKER, "now": _now()})
    print(f"[0017 downgrade] archived {int(res.rowcount or 0)} marker drafts (nothing deleted)")
