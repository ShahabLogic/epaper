"""Item 8 (MEGA-TURN #5): /licenses shows UrduMMLU as approved count plus a separate pending line."""
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.database import SessionLocal
from app.main import app
from app.models import Question

UMM = "MBZUAI/UrduMMLU"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _counts():
    with SessionLocal() as db:
        rows = db.execute(
            select(Question.status, func.count(Question.id)).where(
                Question.source_dataset == UMM, Question.purged_at.is_(None)
            ).group_by(Question.status)
        ).all()
    d = {s: int(n) for s, n in rows}
    return d.get("approved", 0), d.get("draft", 0), d.get("quarantined", 0)


def test_licenses_urdummlu_summary_line_format(client):
    r = client.get("/api/licenses")
    assert r.status_code == 200, r.text
    row = next(s for s in r.json()["sources"] if s["key"] == "urdummlu")
    approved, pending, quarantined = _counts()
    assert row["question_count"] == approved + quarantined
    assert row["pending_review_count"] == pending
    assert row["total_count"] == approved + pending
    if pending:
        expected = (f"UrduMMLU \u2014 {approved + pending:,} total "
                    f"({approved:,} approved, {pending:,} pending review). CC-BY-4.0.")
    else:
        expected = f"UrduMMLU \u2014 {approved:,} approved. CC-BY-4.0."
    assert row["summary_line"] == expected
    assert row["license"] == "CC-BY-4.0"
    assert row["license_url"] and "creativecommons.org" in row["license_url"]
    assert row["attribution_text"]


def test_licenses_summary_line_uses_thousands_separator(client):
    # the owner's example format: "UrduMMLU — 1,460 total (50 approved, 1,410 pending review). CC-BY-4.0."
    pattern = re.compile(r"^UrduMMLU \u2014 [\d,]+ total \([\d,]+ approved, [\d,]+ pending review\)\. CC-BY-4\.0\.$")
    with SessionLocal() as db:
        from app.licensing import registry
        row = next(s for s in registry(db) if s["key"] == "urdummlu")
    assert pattern.match(row["summary_line"]) or row["summary_line"].endswith("approved. CC-BY-4.0.")
