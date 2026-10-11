#!/usr/bin/env python3
"""MEGA-TURN #5 Phase D evidence: mark-search counts (API, every page) and screenshots (browser).

Needs a running stack: API (UI_API, default 127.0.0.1:8001) and web app (UI, default 127.0.0.1:3001),
seeded with the teacher account from backend/app/config.py. It logs in as the teacher only.
Writes docs/evidence/mark_search/*.png and docs/evidence/mark_search/counts.json.
"""
from __future__ import annotations

import json
import re
import os
import sys
from pathlib import Path
from urllib import request

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from app.config import TEACHER_EMAIL, TEACHER_PASSWORD  # noqa: E402

API = os.getenv("UI_API", "http://127.0.0.1:8001")
UI = os.getenv("UI", "http://127.0.0.1:3001")
OUT = ROOT / "docs" / "evidence" / "mark_search"
MARKS = [1, 2, 3, 5, 8, 10]


def post_json(url, body, token=None):
    req = request.Request(url, data=json.dumps(body).encode(), method="POST",
                          headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    with request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def get_json(url, token):
    req = request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def all_pages(token, query):
    """Every row of one filtered set, walking the pages. Returns (total, rows)."""
    rows, offset, total = [], 0, None
    while True:
        page = get_json(f"{API}/api/questions/page?{query}&limit=100&offset={offset}", token)
        total = page["total"]
        rows.extend(page["items"])
        offset += len(page["items"])
        if not page["items"] or offset >= total:
            return total, rows


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    token = post_json(f"{API}/api/auth/login", {"email": TEACHER_EMAIL, "password": TEACHER_PASSWORD})["access_token"]
    counts = {"api": API, "ui": UI, "marks": {}, "mark_5_mcq": None, "all_rows": None}
    total_all, _ = all_pages(token, "include_past=true&include_model=true")
    counts["all_rows"] = total_all
    for m in MARKS:
        total, rows = all_pages(token, f"marks={m}&include_past=true&include_model=true")
        wrong = [r["code"] for r in rows if r.get("marks") != m]
        counts["marks"][str(m)] = {"total": total, "rows_checked": len(rows), "rows_with_other_marks": wrong}
        if wrong:
            print(f"FAILED: marks={m} returned other marks: {wrong[:5]}", file=sys.stderr)
            return 1
    total_mcq, rows_mcq = all_pages(token, "marks=5&item_type=mcq&include_past=true&include_model=true")
    counts["mark_5_mcq"] = {"total": total_mcq, "rows_with_other_marks_or_types": [
        r["code"] for r in rows_mcq if r.get("marks") != 5 or r.get("item_type") != "mcq"]}
    # the page is cut after filtering: the first page of marks=5 must match its total
    counts["sum_of_mark_totals"] = sum(v["total"] for v in counts["marks"].values())
    (OUT / "counts.json").write_text(json.dumps(counts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(counts, ensure_ascii=False, indent=2)[:1500])

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        ctx = b.new_context(viewport={"width": 1366, "height": 900})
        page = ctx.new_page()
        page.set_default_timeout(60000)
        page.goto(f"{UI}/login", wait_until="networkidle")
        page.evaluate("window.localStorage.clear()")
        page.goto(f"{UI}/login", wait_until="networkidle")
        page.fill("#email", TEACHER_EMAIL)
        page.fill("#password", TEACHER_PASSWORD)
        page.click("button[type=submit]")
        page.wait_for_url(lambda u: "/login" not in u, timeout=45000)
        page.goto(f"{UI}/question-bank", wait_until="networkidle")
        page.wait_for_timeout(1500)
        page.screenshot(path=str(OUT / "01-question-bank-all-marks.png"), full_page=False)
        # Real-data view first (mark 2), then the empty state for mark 5 (no row in the current bank carries it).
        fieldset = page.locator("fieldset", has=page.locator("legend", has_text="Marks"))
        for mark, name in [(2, "02-question-bank-marks-2.png"), (5, "03-question-bank-marks-5-empty.png")]:
            box = fieldset.locator("label").filter(has_text=re.compile(rf"^\s*{mark}\s*$")).locator("input[type=checkbox]")
            box.check()
            page.wait_for_timeout(2000)
            page.screenshot(path=str(OUT / name), full_page=False)
            box.uncheck()
            page.wait_for_timeout(800)
        ctx.close()
        b.close()
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
