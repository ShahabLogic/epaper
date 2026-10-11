import os
"""The question bank must explain why nothing in it can be edited.

On a fresh seed all 137 rows are shared, so the bank offers no Edit button —
only "Duplicate into my school". That is *correct*: a school must not be able to
rewrite the project's questions or another school's. But nothing said so, and a
teacher's first day in the bank looked like a broken product rather than a
read-only one.

The banner is deliberately conditional on there being a shared row actually on
screen. A permanent banner would start lying the moment a teacher filtered to
their own questions, and a banner that lies is worse than no banner.

Run:  cd backend && python3 -m pytest tests/test_ui_question_bank.py -q
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

BACKEND = Path(__file__).resolve().parent.parent
FRONTEND = BACKEND.parent / "frontend"

UI = os.getenv("PAPERDESK_UI_URL", "http://127.0.0.1:3001")
API = os.getenv("PAPERDESK_API_URL", "http://127.0.0.1:8001")


def _source(name: str) -> str:
    return (FRONTEND / name).read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# source-level invariant — always runs
# --------------------------------------------------------------------------
def test_the_banner_only_claims_shared_questions_are_shared():
    """It must be conditional on a shared row being visible, not unconditional.

    The copy says "These are shared board questions." Filtering to your own
    questions and still being told that is the kind of small dishonesty that
    teaches people to stop reading banners.
    """
    src = _source("app/question-bank/page.tsx")
    m = re.search(r"questions\.some\(\(q\)\s*=>\s*!q\.editable\)", src)
    assert m, (
        "the shared-content banner is rendered unconditionally. Gate it on "
        "`questions.some((q) => !q.editable)` so it stops appearing once the "
        "list holds no shared rows."
    )
    # and it must not be shown to roles that cannot duplicate anything anyway
    assert re.search(r"canWrite\s*&&\s*questions\.some\(\(q\)\s*=>\s*!q\.editable\)", src), (
        "the banner is shown regardless of canWrite, so read-only roles are told "
        "to click a button they do not have"
    )


# --------------------------------------------------------------------------
# browser checks — skip when the live stack cannot be driven
# --------------------------------------------------------------------------
def _stack_ready():
    try:
        urllib.request.urlopen(UI + "/login", timeout=5)
        req = urllib.request.Request(
            f"{API}/api/auth/login",
            data=json.dumps({"email": "teacher@school.pk",
                             "password": "physics123"}).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            json.load(r)["access_token"]
    except Exception as exc:  # noqa: BLE001
        return False, f"live stack unavailable ({type(exc).__name__}: {exc})"
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            b = p.chromium.launch()
            b.close()
    except Exception as exc:  # noqa: BLE001
        return False, f"no usable chromium binary ({type(exc).__name__}: {exc})"
    return True, ""


_READY = None
_REASON = ""


def ready():
    global _READY, _REASON
    if _READY is None:
        _READY, _REASON = _stack_ready()
    return _READY


needs_browser = pytest.mark.skipif(
    not ready(), reason=_REASON or "live stack unavailable")

BANNER = """() => [...document.querySelectorAll('p')]
  .filter(e => /Duplicate into my school/.test(e.textContent || ''))
  .map(e => (e.textContent || '').trim())"""


def _browser():
    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1366, "height": 768})
    page = ctx.new_page()
    page.set_default_timeout(60000)
    return pw, b, page


def _open_bank(page, email, password):
    page.goto(f"{UI}/login", wait_until="networkidle")
    page.evaluate("window.localStorage.clear()")
    page.goto(f"{UI}/login", wait_until="networkidle")
    page.fill("#email", email)
    page.fill("#password", password)
    page.click("button[type=submit]")
    page.wait_for_url(lambda u: "/login" not in u, timeout=45000)
    page.wait_for_load_state("networkidle")
    page.goto(f"{UI}/question-bank", wait_until="networkidle")
    page.wait_for_timeout(2200)


@needs_browser
def test_a_teacher_who_can_duplicate_is_told_how():
    pw, b, page = _browser()
    try:
        _open_bank(page, "teacher@school.pk", "physics123")
        banners = page.evaluate(BANNER)
        assert banners, (
            "no shared-content banner on /question-bank. With 137 shared rows and "
            "no Edit button, the bank gives a teacher no way to know that "
            "duplicating is the route to an editable copy."
        )
        assert "shared" in banners[0].lower(), f"banner copy: {banners[0]!r}"
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_a_read_only_role_is_not_told_to_click_a_button_it_does_not_have():
    """The student role has no Duplicate action; the banner must not promise one."""
    pw, b, page = _browser()
    try:
        _open_bank(page, "student@school.pk", "student123")
        assert page.evaluate(BANNER) == [], (
            "the shared-content banner is shown to a role that cannot duplicate, "
            "instructing them to click a button that is not rendered"
        )
    finally:
        b.close()
        pw.stop()
