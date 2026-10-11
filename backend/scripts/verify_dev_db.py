"""Check dev.db against the expected post-reset state. Exits non-zero on any mismatch."""
import os
import sqlite3
import sys
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "dev.db"
c = sqlite3.connect(DB)


def one(sql, *args):
    return c.execute(sql, args).fetchone()[0]


def table_exists(name):
    return one("select count(*) from sqlite_master where type='table' and name=?", name) == 1


def count(table):
    return one(f"select count(*) from {table}") if table_exists(table) else None


report = {
    "users": count("users"),
    "schools": count("schools"),
    "questions": count("questions"),
    "questions_global_approved": one("select count(*) from questions where school_id is null and status='approved'"),
    "questions_global_quarantined": one("select count(*) from questions where school_id is null and status='quarantined'"),
    "questions_school_owned": one("select count(*) from questions where school_id is not null"),
    "papers": count("papers"),
    "question_slos": count("question_slos"),
    "slo_tag_proposals": count("slo_tag_proposals"),
    "slo_tag_proposals_committed": one("select count(*) from slo_tag_proposals where state='committed'") if table_exists("slo_tag_proposals") else None,
    "slo_tag_states": c.execute("select state, count(*) from slo_tag_proposals group by state").fetchall() if table_exists("slo_tag_proposals") else None,
    "duplicate_decisions": count("duplicate_decisions"),
    "paper_revisions": count("paper_revisions"),
    "source_purges": count("source_purges"),
    "audit_log": count("audit_log"),
    "tier_b_usage": count("tier_b_usage"),
    "alembic": c.execute("select version_num from alembic_version").fetchone()[0] if table_exists("alembic_version") else None,
}
for k, v in report.items():
    print(f"{k:30} {v}")

expected = {
    "users": 6, "schools": 2, "papers": 0, "question_slos": 0,
    "questions_global_quarantined": 12, "questions_school_owned": 0,
    "slo_tag_proposals_committed": 0, "duplicate_decisions": 0, "paper_revisions": 0,
    "source_purges": 0, "tier_b_usage": 0, "alembic": "0010_history_and_duplicates",
}
bad = {k: (report[k], v) for k, v in expected.items() if report[k] != v}
if report["questions_global_approved"] + report["questions_global_quarantined"] != 149:
    bad["questions_total_149"] = (report["questions_global_approved"] + report["questions_global_quarantined"], 149)
if report["slo_tag_proposals"] != 137:
    bad["slo_tag_proposals_137"] = (report["slo_tag_proposals"], 137)
if bad:
    print("MISMATCH:", bad)
    sys.exit(1)
print("dev.db matches the expected reset state.")
