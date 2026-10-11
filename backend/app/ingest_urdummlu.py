"""Phase A of MEGA-TURN #5: ingest the UrduMMLU Tier A rows (official-board MCQs, CC-BY-4.0).

Only the board-sourced rows are read: the 1,691 rows listed in
`data/processed/urdummlu_tier_a_board_sourced.csv` (FBISE and BISE Multan). The 25,282
third-party rows (Ustad 360, MCQ Times, TestPoint PK, eTest, ExamAunty, GoTest, PakMCQs) are
NOT read here. Tier B stays out of the bank until the owner decides on it (DATA_SOURCES.md §13).

Every row lands as `status='draft'`: it sits in the review queue and is invisible to the bank
and to every paper draw until a human approves it. Nothing is tagged with SLOs here.

Idempotent: a row is skipped when its stem already exists in the bank, or its code exists.

    python -m app.ingest_urdummlu --source ../data/raw/urdummlu_full.json \
        --csv ../data/processed/urdummlu_tier_a_board_sourced.csv [--dry-run]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from app.ingest_guard import canonical_name, excluded_names_in

LICENSE = "CC-BY-4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
DATASET = "MBZUAI/UrduMMLU"   # the value the licensing registry and disclosure already match on
DATASET_URL = "https://huggingface.co/datasets/MBZUAI/UrduMMLU"
CODE_PREFIX = "UMM"
BOARD_PREFIXES = ("FBISE", "BISE Multan")

LEVEL_TO_CLASS = {"SSC-I": 9, "SSC-II": 10, "HSSC-I": 11, "HSSC-II": 12}

# UrduMMLU subdomain (lower case) -> the subject name the bank uses.
SUBJECT_MAP = {
    "physics": "Physics", "chemistry": "Chemistry", "biology": "Biology",
    "mathematics": "Mathematics", "general science": "General Science",
    "computer science": "Computer Science", "islamic studies": "Islamiat",
    "pakistan studies": "Pakistan Studies", "urdu literature": "Urdu",
    "urdu language": "Urdu", "urdu grammar": "Urdu", "economics": "Economics",
    "education": "Education", "civics": "Civics", "geography": "Geography",
    "psychology": "Psychology", "sociology": "Sociology", "commerce": "Commerce",
    "general knowledge": "General Knowledge", "ethics": "Ethics",
    "health and physical education": "Health and Physical Education", "fine arts": "Fine Arts",
}
#: Teacher-training content, not a school subject for classes 9-12. Excluded, counted as such.
NOT_SCHOOL_SUBJECTS = {"professional studies"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def is_board_sourced(row: dict) -> bool:
    names = [s.get("name", "") for s in row.get("source") or []]
    return bool(names) and all(n.startswith(BOARD_PREFIXES) for n in names)


def board_and_year(name: str) -> tuple[str, int | None]:
    year = re.search(r"(19|20)\d{2}", name)
    board = "BISE Multan" if name.startswith("BISE Multan") else "FBISE"
    return board, int(year.group(0)) if year else None


def load_selection(source_json: Path, csv_path: Path | None) -> tuple[list[dict], dict]:
    """Board-only rows. Rows that also name a third-party site (e.g. Ustad 360) are excluded.

    The CSV is a cross-check: it lists 1,691 "board-sourced" rows, but 48 of them also name
    Ustad 360. Those 48 are excluded here, and the difference is returned for the report.
    """
    rows = json.loads(source_json.read_text(encoding="utf-8"))
    info: dict = {}
    if csv_path is not None:
        with csv_path.open(encoding="utf-8") as fh:
            csv_ids = {int(r["id"]) for r in csv.DictReader(fh)}
        by_id = {int(r["id"]): r for r in rows}
        info["csv_rows"] = len(csv_ids)
        info["csv_rows_with_third_party_source"] = sum(
            1 for i in csv_ids if i in by_id and not is_board_sourced(by_id[i]))
    selected = [r for r in rows if is_board_sourced(r)]
    info["board_only_rows"] = len(selected)
    return selected, info


def to_fields(row: dict, now: datetime) -> dict | None:
    """Map one upstream row to bank fields. Returns None (and the caller counts it) if it can't be used."""
    level = row.get("level")
    if level not in LEVEL_TO_CLASS:
        return None
    options = row.get("options") or {}
    if len(options) != 4 or row.get("correct_key") not in options:
        return None
    sub = (row.get("subdomain") or "").strip().lower()
    subject = SUBJECT_MAP.get(sub)
    if subject is None:
        return None  # includes NOT_SCHOOL_SUBJECTS; the caller reports the reason
    first = row["source"][0]
    board, year = board_and_year(first["name"])
    correct = row["correct_key"]
    return {
        "code": f"{CODE_PREFIX}-{int(row['id']):05d}",
        "class_level": LEVEL_TO_CLASS[level],
        "subject": subject,
        "chapter_no": 0,               # best-effort chapter is not known; 0 = unassigned
        "item_type": "mcq",
        "language": "ur",
        "difficulty": "medium",
        "bloom_level": 1,
        "marks": 1,
        "stem_ur": row["question"],
        "answer_ur": options[correct],
        "source_dataset": DATASET,
        "source_url": DATASET_URL,
        "license": LICENSE,
        "license_url": LICENSE_URL,
        "attribution_text": f"Source: MBZUAI/UrduMMLU (CC-BY-4.0) · Original: {first['name']}",
        "ingested_at": now.isoformat(),
        "source_type": "dataset",
        "status": "draft",
        "tier": "A",
        "upstream_source_name": first["name"],
        "upstream_source_url": first.get("url"),
        "board": board,
        "year": year,
        "session": None,
        "tags": {"upstream_id": int(row["id"]), "subdomain": sub, "domain": row.get("domain"),
                 "level": level, "length_tier": row.get("length_tier")},
        "_options": [{"label": k, "text": options[k], "is_correct": k == correct, "sort_order": i}
                     for i, k in enumerate(sorted(options))],
    }


def ingest(db, rows: list[dict], *, actor_email: str = "system:urdummlu-ingest", now: datetime | None = None) -> dict:
    """Write draft questions. Commits once. Returns counts (and an audit row describing the batch)."""
    from app.models import AuditLog, Question, QuestionOption

    now = now or _now()
    existing_stems = set(db.execute(select(Question.stem_ur).where(Question.stem_ur.is_not(None))).scalars())
    existing_codes = set(db.execute(select(Question.code).where(Question.code.like(f"{CODE_PREFIX}-%"))).scalars())
    skipped = Counter()
    skip_log: list[dict] = []
    added = 0
    for row in rows:
        # R-59: a row that names an excluded upstream source is never imported as UrduMMLU.
        # The skip is counted and logged with its reason, so the import report shows it.
        excluded = excluded_names_in(row)
        if excluded:
            skipped["excluded upstream source"] += 1
            skip_log.append({"dataset": DATASET, "row_id": row.get("id"),
                             "upstream_source": canonical_name(excluded[0]),
                             "reason": "excluded upstream source"})
            continue
        fields = to_fields(row, now)
        if fields is None:
            skipped["unusable (level, subdomain or options)"] += 1
            continue
        if fields["stem_ur"] in existing_stems:
            skipped["duplicate stem"] += 1
            continue
        if fields["code"] in existing_codes:
            skipped["duplicate code"] += 1
            continue
        options = fields.pop("_options")
        q = Question(**fields)
        q.options = [QuestionOption(**o) for o in options]
        db.add(q)
        existing_stems.add(fields["stem_ur"])
        existing_codes.add(fields["code"])
        added += 1
    db.flush()
    db.add(AuditLog(school_id=None, actor_email=actor_email, action="bank.ingest_urdummlu",
                    entity="question", entity_id=None,
                    detail={"added": added, "skipped": dict(skipped), "status": "draft",
                            "source_dataset": DATASET, "license": LICENSE,
                            "skip_log": skip_log}, created_at=now))
    db.commit()
    return {"added": added, "skipped": dict(skipped), "considered": len(rows), "skip_log": skip_log}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--source", required=True, type=Path)
    ap.add_argument("--csv", type=Path, default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    rows, info = load_selection(args.source, args.csv)
    digest = hashlib.sha256(args.source.read_bytes()).hexdigest()
    print(f"source {args.source.name} sha256 {digest}")
    print(json.dumps(info))
    usable = [r for r in rows if to_fields(r, _now()) is not None]
    reasons = Counter(r.get("subdomain") for r in rows if to_fields(r, _now()) is None)
    print(f"usable after mapping: {len(usable)}; unusable: {len(rows) - len(usable)} {dict(reasons)}")
    if args.dry_run:
        return 0
    from app.database import SessionLocal
    # Excluded-source rows are passed in too, so each skip is logged (R-59). ingest() does the skipping.
    # Only the rows that are in the Tier A candidate list are logged one by one (the CSV's 48).
    # The rest of the upstream file is counted in total, not logged, because it was never a candidate.
    upstream = json.loads(args.source.read_text(encoding="utf-8"))
    candidate_ids = set()
    if args.csv is not None:
        with args.csv.open(encoding="utf-8") as fh:
            candidate_ids = {int(r["id"]) for r in csv.DictReader(fh)}
    guarded = [r for r in upstream if excluded_names_in(r) and int(r["id"]) in candidate_ids]
    info["excluded_upstream_in_candidates"] = len(guarded)
    info["excluded_upstream_in_full_file"] = sum(1 for r in upstream if excluded_names_in(r))
    with SessionLocal() as db:
        result = ingest(db, rows + guarded)
    result["selection"] = info
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
