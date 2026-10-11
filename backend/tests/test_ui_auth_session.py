"""Sign-in must survive a stale token in the browser.

The owner's report: "after entering credentials I am logged out again and see 'Not
authenticated'". Reproduced in the browser (see docs/evidence/auth-diagnosis/DIAGNOSIS.md):

1. The sign-in page sent anyone holding ANY stored token straight to the landing page, so the
   form never appeared. Pages then called the API with the stale token, got 401, and the
   session was cleared.
2. A 401 from a request sent with an OLD token could arrive after the user had signed in again
   (another tab, or a slow request). It cleared the NEW session, leaving the user "not
   authenticated".

Fixes under test:
- the sign-in page confirms a stored token with /api/auth/me before it redirects, and
  shows the form when the token is stale;
- a 401 ends the session only when it came from the token that is stored now.

Run:  bash scripts/run_ui_tests.sh tests/test_ui_auth_session.py -q
Source-level checks always run. Browser checks skip when the live stack is absent.
"""
import json
import os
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
TEACHER = ("teacher@school.pk", "physics123")

# A well-formed JWT signed with the wrong key: the server must answer 401 "Invalid or expired token".
STALE = ("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
         "eyJzdWIiOiI5OTkiLCJyb2xlIjoidGVhY2hlciIsInNjaG9vbCI6MX0.AAAA")


def _source(name: str) -> str:
    return (FRONTEND / name).read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# source-level invariants — always run
# --------------------------------------------------------------------------
def test_login_page_never_redirects_on_token_presence_alone():
    """The old guard `if (auth.token) router.replace(...)` hid the form for stale tokens."""
    src = _source("app/login/page.tsx")
    assert not re.search(r"if\s*\(\s*auth\.token\s*\)\s*router\.replace", src), (
        "login page redirects on token presence alone; it must confirm with /api/auth/me first")
    assert "api\n      .me()" in src or "api.me()" in src, (
        "login page must confirm a stored token with api.me() before redirecting")


def test_401_clears_session_only_for_the_token_that_caused_it():
    src = _source("lib/api.ts")
    fn = src[src.index("function endSessionIfUnauthorised"):]
    fn = fn[:fn.index("\n}\n") + 3]
    assert "tokenUsed" in fn, "endSessionIfUnauthorised must receive the token that was sent"
    assert "auth.token !== tokenUsed" in fn, (
        "a late 401 from an old token must not clear a newer session")
    # every call site must pass the token, not a boolean
    assert "Boolean(token)" not in src, "call sites must pass the token used, not Boolean(token)"


# --------------------------------------------------------------------------
# browser checks — skip when the live stack cannot be driven
# --------------------------------------------------------------------------
def _stack_ready():
    try:
        urllib.request.urlopen(UI + "/login", timeout=5)
        req = urllib.request.Request(f"{API}/api/config")
        urllib.request.urlopen(req, timeout=10)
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


def _browser():
    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1366, "height": 900})
    return pw, b, ctx


def _sign_in(page, email=TEACHER[0], password=TEACHER[1]):
    page.fill("#email", email)
    page.fill("#password", password)
    page.click("button[type=submit]")


@needs_browser
def test_stale_token_shows_sign_in_form_and_signing_in_works():
    pw, b, ctx = _browser()
    try:
        page = ctx.new_page()
        page.set_default_timeout(60000)
        page.goto(f"{UI}/login", wait_until="networkidle")
        page.evaluate(
            "t => { localStorage.setItem('rsp_token', t);"
            " localStorage.setItem('rsp_user', JSON.stringify({id: 999, role: 'teacher',"
            " school_id: 1, name: 'x', email: 'x'})); localStorage.setItem('rsp_landing', '/teacher'); }",
            STALE)
        visited = []
        page.on("framenavigated", lambda f: visited.append(f.url) if f == page.main_frame else None)
        page.reload(wait_until="networkidle")

        # The form must appear, and the page must stay on /login while it does. Bouncing to
        # /teacher and back is the bug: the end state looks the same, so check the path too.
        page.wait_for_selector("#email", state="visible", timeout=20000)
        page.wait_for_selector("[data-testid=session-expired]", timeout=20000)
        assert visited and all("/login" in u for u in visited), (
            f"the page left /login before the form appeared: {visited}")
        assert page.evaluate("() => localStorage.getItem('rsp_token')") is None, (
            "a stale token must be cleared once the server has rejected it")

        _sign_in(page)
        page.wait_for_url(lambda u: "/login" not in u, timeout=45000)
        page.wait_for_load_state("networkidle")
        assert page.url.endswith("/teacher"), page.url
        assert page.evaluate("() => !!localStorage.getItem('rsp_token')"), "sign-in must store a token"
        # the workspace must be usable with the new token: no 401 on its own calls
        body = page.inner_text("body")
        assert "Not authenticated" not in body and "Invalid or expired" not in body
        assert "Your session has ended" not in body
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_late_401_from_old_token_does_not_end_the_new_session():
    """Tab B signs in while tab A's request (sent with the old token) is still in flight.
    When that 401 finally arrives, tab B's session must survive."""
    pw, b, ctx = _browser()
    held = []  # the one slow stale-token request, answered later by the test

    def hold_stale(route, request):
        auth = request.headers.get("authorization") or ""
        # Tabs share localStorage, so the sign-in POST also carries the stale header. The server
        # ignores auth on the login call, so it must reach the server: never hold or drop it.
        if STALE not in auth or "/api/auth/login" in request.url:
            route.continue_()
        elif not held:
            # Hold ONE request: it is the slow one. Holding every stale call would pin all of
            # Chromium's per-host connections and starve tab B's sign-in request.
            held.append(route)
        else:
            route.abort()  # the other stale calls: drop them so they do not occupy sockets

    ctx.route("**/api/**", hold_stale)
    try:
        tab_b = ctx.new_page()          # the sign-in form
        tab_b.set_default_timeout(60000)
        tab_b.goto(f"{UI}/login", wait_until="networkidle")
        tab_b.wait_for_selector("#email", state="visible")

        tab_a = ctx.new_page()          # an older page holding the stale token
        tab_a.set_default_timeout(60000)
        tab_a.goto(f"{UI}/login", wait_until="domcontentloaded")
        tab_a.evaluate(
            "t => { localStorage.setItem('rsp_token', t);"
            " localStorage.setItem('rsp_user', JSON.stringify({id: 999, role: 'teacher',"
            " school_id: 1, name: 'x', email: 'x'})); localStorage.setItem('rsp_landing', '/teacher'); }",
            STALE)
        tab_a.goto(f"{UI}/teacher", wait_until="domcontentloaded")
        for _ in range(60):             # wait for the stale calls to be held
            if held:
                break
            tab_a.wait_for_timeout(250)
        assert held, "the stale-token request should be in flight in tab A"

        _sign_in(tab_b)
        tab_b.wait_for_url(lambda u: "/login" not in u, timeout=45000)
        new_token = tab_b.evaluate("() => localStorage.getItem('rsp_token')")
        assert new_token, "tab B must have a token after sign-in"

        # now the slow stale request fails
        for route in held:
            route.fulfill(status=401, content_type="application/json",
                          body=json.dumps({"detail": "Invalid or expired token"}))
        tab_a.wait_for_timeout(2500)

        assert tab_b.evaluate("() => localStorage.getItem('rsp_token')") == new_token, (
            "a late 401 from an old token wiped the new session")
        tab_b.goto(f"{UI}/teacher", wait_until="networkidle")
        tab_b.wait_for_timeout(1500)
        assert "/login" not in tab_b.url, f"tab B was logged out: {tab_b.url}"
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_valid_stored_token_still_goes_straight_to_the_workspace():
    pw, b, ctx = _browser()
    try:
        page = ctx.new_page()
        page.set_default_timeout(60000)
        page.goto(f"{UI}/login", wait_until="networkidle")
        _sign_in(page)
        page.wait_for_url(lambda u: "/login" not in u, timeout=45000)
        page.goto(f"{UI}/login", wait_until="networkidle")
        page.wait_for_url(lambda u: u.endswith("/teacher"), timeout=20000)
    finally:
        b.close()
        pw.stop()
