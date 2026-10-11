"""The site root must send signed-out visitors to /login with a real redirect.

Found on the production stack: the root page was prerendered at build time, so "/" answered
307 with an HTML error shell and NO Location header. Browsers then showed a blank page.

Fix under test: app/page.tsx is rendered per request (`dynamic = 'force-dynamic'`).

Source check always runs. The live check needs the UI stack (scripts/run_ui_tests.sh) and skips
without it. The production check is in scripts/verify_prod_stack.py.
"""
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
UI = os.getenv("PAPERDESK_UI_URL", "http://127.0.0.1:3001")


def test_root_page_is_rendered_per_request_not_prerendered():
    src = (FRONTEND / "app/page.tsx").read_text(encoding="utf-8")
    assert re.search(r"export\s+const\s+dynamic\s*=\s*['\"]force-dynamic['\"]", src), (
        "app/page.tsx must set dynamic = 'force-dynamic'; otherwise the redirect is prerendered "
        "and served as a 307 without a Location header")
    assert "redirect('/login')" in src or 'redirect("/login")' in src


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _stack_up() -> bool:
    try:
        urllib.request.urlopen(UI + "/login", timeout=3)
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _stack_up(), reason="UI stack not running (use scripts/run_ui_tests.sh)")
def test_root_redirects_to_login_with_a_location_header():
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        opener.open(UI + "/", timeout=10)
        pytest.fail("GET / answered without redirecting")
    except urllib.error.HTTPError as e:
        assert e.code in (307, 308), f"expected a redirect, got {e.code}"
        location = e.headers.get("Location", "")
        assert location.endswith("/login"), f"Location header missing or wrong: {location!r}"
