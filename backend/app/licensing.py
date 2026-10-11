"""The licence registry: one builder, two audiences.

`seed_data/sources.json` holds the licence FACTS (name, licence, licence URL, required
attribution text, statement of limitation). The database holds the live counts and,
per school, whether a quarantined pool is switched on. This module merges the two so
`/api/admin/sources` (SchoolAdmin view) and `/api/licenses` (public page) can never
disagree with each other or with the database.

The public view deliberately exposes no school state: it is a licence record, not a
tenant report.
"""
from __future__ import annotations

import json
import re
from typing import Optional

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app import config
from app.models import Question, School

PUBLIC_TIERS = ("A", "B", "A+B")


def _load_doc() -> dict:
    return json.loads((config.SEED_DIR / "sources.json").read_text("utf-8"))


#: Below this length a source name is too generic to prefix-match on safely.
_MIN_TOKEN = 4


def lookup(source_id: str) -> Optional[dict]:
    """Find a registry entry by its key ("ustad360") or its name ("Ustad 360").

    Matching is deliberately forgiving about case, punctuation and spacing — the
    person typing a `source_id` into a takedown URL is working from an email from a
    rights-holder, not from our JSON. It is NOT forgiving about meaning: an unknown
    identifier returns None rather than the nearest thing.
    """
    needle = _norm(source_id)
    if not needle:
        return None
    for src in _load_doc()["sources"]:
        if needle in {_norm(src["key"]), _norm(src["name"])}:
            return src
    return None


def _norm(value: str) -> str:
    """lowercase, strip punctuation, collapse separators: "Ustad 360" -> "ustad-360"."""
    return re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")


def distinct_source_values(db: Session) -> list[str]:
    """Every literal `upstream_source_name` / `source_dataset` value we hold rows for.

    Read once and matched in Python: the number of distinct sources is tiny, and doing
    it here keeps the matching rules readable instead of expressing them as per-dialect
    SQL.
    """
    rows = db.execute(
        select(Question.upstream_source_name, Question.source_dataset).distinct()
    ).all()
    out: set[str] = set()
    for upstream, dataset in rows:
        for value in (upstream, dataset):
            if value:
                out.add(value)
    return sorted(out)


def belongs_to(entry: dict, value: str) -> bool:
    """True when a stored source value is this registry source.

    The registry carries human titles — "FBISE — Federal Board past papers" — while the
    question rows carry the short name the board itself uses, "FBISE". They are the same
    source and have to resolve to each other, or the public licence record cheerfully
    reports a count of **zero** for a source we hold fifty questions from, which is
    worse than reporting nothing at all.
    """
    key, name = _norm(entry["key"]), _norm(entry["name"])
    norm = _norm(value)
    if norm in {key, name}:
        return True
    # "FBISE" -> "FBISE — Federal Board past papers": a whole-word prefix of the title.
    return len(norm) >= _MIN_TOKEN and name.startswith(norm + "-")


def values_for(db: Session, source_id: str) -> list[str]:
    """The stored source values belonging to the registry source `source_id`."""
    entry = lookup(source_id)
    if entry is None:
        return []
    return [v for v in distinct_source_values(db) if belongs_to(entry, v)]


def status_counts_for_values(db: Session, values: list[str]) -> dict[str, int]:
    """Counts by status for a set of stored source values (purged rows excluded)."""
    if not values:
        return {}
    rows = db.execute(
        select(Question.status, func.count(Question.id)).where(
            or_(
                Question.upstream_source_name.in_(values),
                Question.source_dataset.in_(values),
            ),
            Question.purged_at.is_(None),
        ).group_by(Question.status)
    ).all()
    return {status: int(n) for status, n in rows}


def counts_for_values(db: Session, values: list[str]) -> tuple[int, int]:
    """(total, quarantined) question counts for a set of stored source values.

    Dialect-neutral: a CASE expression, not `iif()` (SQLite-only).
    """
    if not values:
        return 0, 0
    quarantined_flag = case((Question.status == "quarantined", 1), else_=0)
    total, quarantined = db.execute(
        select(func.count(Question.id), func.sum(quarantined_flag)).where(
            or_(
                Question.upstream_source_name.in_(values),
                Question.source_dataset.in_(values),
            ),
            # A purged row is withdrawn: the public licence record must not go on
            # claiming we hold questions we were asked to remove (Slice 2.5).
            Question.purged_at.is_(None),
        )
    ).one()
    return int(total), int(quarantined or 0)


def registry(db: Session, school: Optional[School] = None) -> list[dict]:
    """Every third-party source we hold, with licence facts and live counts.

    Pass a `school` for the admin view (adds enabled/disabled and the last acceptance
    date); leave it out for the public licence record.
    """
    doc = _load_doc()
    stored = distinct_source_values(db)
    last_accepted = (
        school.tier_b_accepted_at.isoformat()
        if school and school.tier_b_accepted_at
        else None
    )

    rows: list[dict] = []
    for src in doc["sources"]:
        if src["tier"] not in PUBLIC_TIERS:
            continue
        # Count by the values actually stored on the rows, not by the registry's
        # display name — see `belongs_to`. This is also why the dataset needs no
        # special case any more: its own value ("MBZUAI/UrduMMLU") is on every row it
        # wrapped, so the general path already covers all 62.
        by_status = status_counts_for_values(
            db, [v for v in stored if belongs_to(src, v)]
        )
        approved = by_status.get("approved", 0)
        pending = by_status.get("draft", 0)
        quarantined = by_status.get("quarantined", 0)
        label = src.get("display_name", src["name"])  # "UrduMMLU" for upstream name "MBZUAI/UrduMMLU"
        row = {
            "key": src["key"],
            "name": src["name"],
            "what": src["what"],
            "tier": src["tier"],
            "license": src["license"],
            "license_url": src["license_url"],
            "source_url": src["source_url"],
            "attribution_text": src["attribution_text"],
            "statement_of_limitation": src["statement_of_limitation"],
            # Public counts are approved questions only. Drafts are shown on their own line.
            # Held = approved + quarantined: the wrapper contract from Slice 3 (a dataset counts every
            # row it brought in, Tier A and Tier B alike). Drafts are NOT held; they have their own line.
            "question_count": approved + quarantined,
            "pending_review_count": pending,
            "total_count": approved + pending,
            "quarantined_count": quarantined,
            "summary_line": (
                f"{label} \u2014 {approved + pending:,} total "
                f"({approved:,} approved, {pending:,} pending review). {src['license']}."
                if pending else
                f"{label} \u2014 {approved:,} approved. {src['license']}."
            ),
            "licenses_path": f"/licenses/{src['key']}",
        }
        if school is not None:
            row["enabled"] = (
                bool(school.tier_b_active) if src["tier"] in ("B", "A+B") else None
            )
            row["last_disclaimer_accepted_at"] = last_accepted
        rows.append(row)
    return rows


def excluded_sources() -> list[dict]:
    """Sources we deliberately do NOT hold — published so the reasoning is auditable."""
    return _load_doc().get("excluded_sources", [])


def registry_meta() -> dict:
    doc = _load_doc()
    return {
        "last_reviewed": doc.get("last_reviewed"),
        "note": doc.get("note"),
        "statement_of_limitation": next(
            (s["statement_of_limitation"] for s in doc["sources"] if s["key"] == "urdummlu"),
            None,
        ),
    }
