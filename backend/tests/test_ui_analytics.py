"""Phase D — the /admin/analytics page, walked in a browser on the test stack.

Run:  bash scripts/run_ui_tests.sh tests/test_ui_analytics.py -q

The page must show the same numbers the API returns, render every section, send a teacher away
without showing any school numbers, and raise no uncaught page errors. Screenshots are written to docs/evidence/ui-walk/.
The source check always runs; the browser checks skip when the UI stack is not running.
"""
import json
import os
import re
import urllib.request
from pathlib import Path

import pytest

from app.config import SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD, TEACHER_EMAIL, TEACHER_PASSWORD

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
EVIDENCE = ROOT / "docs" / "evidence" / "ui-walk"
UI = os.getenv("PAPERDESK_UI_URL", "http://127.0.0.1:3001")
API = os.getenv("PAPERDESK_API_URL", "http://127.0.0.1:8001")


def _stack_up() -> bool:
    try:
        urllib.request.urlopen(UI + "/login", timeout=3)
        urllib.request.urlopen(API + "/api/config", timeout=3)
        return True
    except Exception:
        return False


needs_stack = pytest.mark.skipif(not _stack_up(),
                                 reason="UI stack not running (use scripts/run_ui_tests.sh)")


def test_analytics_page_declares_every_section_the_walk_checks():
    src = (FRONTEND / "app/admin/analytics/page.tsx").read_text(encoding="utf-8")
    for testid in ("analytics-bank", "analytics-heatmap", "analytics-usage",
                   "analytics-teachers", "heat-cell", "teacher-row"):
        assert f'data-testid="{testid}"' in src, f"analytics page lost {testid}"


def _api(path, headers=None):
    req = urllib.request.Request(API + path, headers=headers or {})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def _token(email, password):
    req = urllib.request.Request(
        API + "/api/auth/login", data=json.dumps({"email": email, "password": password}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["access_token"]


def _browser():
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    b = pw.chromium.launch()
    page = b.new_context(viewport={"width": 1366, "height": 900}).new_page()
    page.set_default_timeout(60000)
    return pw, b, page


def _login(page, email, password):
    page.goto(f"{UI}/login", wait_until="networkidle")
    page.fill("#email", email)
    page.fill("#password", password)
    page.click("button[type=submit]")
    page.wait_for_url(lambda u: "/login" not in u, timeout=45000)
    page.wait_for_load_state("networkidle")


def _number_after(page, label):
    """The big number shown under a bank label, e.g. 'Written by this school' -> 3."""
    text = page.locator("[data-testid=analytics-bank]").inner_text()
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    i = lines.index(label)
    return int(lines[i + 1])


@needs_stack
def test_principal_sees_the_analytics_page_match_the_api():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    token = _token(SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)
    api = _api("/api/admin/analytics", {"Authorization": f"Bearer {token}"})

    pw, b, page = _browser()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        _login(page, SCHOOL_ADMIN_EMAIL, SCHOOL_ADMIN_PASSWORD)
        page.goto(f"{UI}/admin/analytics", wait_until="networkidle")
        page.wait_for_selector("[data-testid=analytics-bank]", timeout=60000)
        page.wait_for_selector("[data-testid=teacher-row]", timeout=60000)
        page.wait_for_timeout(400)

        assert _number_after(page, "Questions you can use") == api["bank"]["visible"]
        assert _number_after(page, "Shared board bank") == api["bank"]["shared"]
        assert _number_after(page, "Written by this school") == api["bank"]["own"]
        assert _number_after(page, "Archived by this school") == api["bank"]["archived_own"]

        cells = page.locator("[data-testid=heat-cell]").count()
        expected_cells = len(api["heatmap"]["cells"]) * len(api["heatmap"]["cells"][0])
        assert cells == expected_cells, f"heat-map shows {cells} cells, expected {expected_cells}"

        rows = page.locator("[data-testid=teacher-row]").count()
        assert rows == len(api["teachers"]), "one staff row per person"

        assert page.locator("[data-testid=analytics-usage]").count() == 1, "usage section must render"

        page.locator("[data-testid=analytics-bank]").scroll_into_view_if_needed()
        page.screenshot(path=str(EVIDENCE / "analytics-principal-bank-1366.png"))
        page.locator("[data-testid=analytics-heatmap]").screenshot(
            path=str(EVIDENCE / "analytics-principal-heatmap-1366.png"))
        page.locator("[data-testid=analytics-teachers]").screenshot(
            path=str(EVIDENCE / "analytics-principal-staff-1366.png"))
        page.screenshot(path=str(EVIDENCE / "analytics-principal-full-1366.png"), full_page=True)
        assert not errors, f"uncaught page errors: {errors}"
    finally:
        b.close()
        pw.stop()


@needs_stack
def test_a_teacher_is_sent_away_from_the_analytics_page_and_sees_no_numbers():
    """The page guards on school_admin: a teacher is sent to their own landing page, not shown a
    dead end, and the school's numbers are never rendered for them."""
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    pw, b, page = _browser()
    try:
        _login(page, TEACHER_EMAIL, TEACHER_PASSWORD)
        page.goto(f"{UI}/admin/analytics", wait_until="networkidle")
        page.wait_for_url(lambda u: "/admin/analytics" not in u, timeout=30000)
        page.wait_for_load_state("networkidle")
        assert "/admin/analytics" not in page.url, f"teacher stayed on {page.url}"
        assert page.locator("[data-testid=analytics-bank]").count() == 0
        assert page.locator("[data-testid=analytics-teachers]").count() == 0
        page.screenshot(path=str(EVIDENCE / "analytics-teacher-redirected-1366.png"))
    finally:
        b.close()
        pw.stop()
