"""A withdrawn question must say so on screen, not just in the exported PDF.

Defect found in the Phase 2 walk: after a takedown the paper screen (/paper/[id]) showed the
withdrawn item with no text and no notice. The exporters already printed "Content removed"
(backend/app/export/obligations.py). This module keeps the on-screen notice in place.

* The source-level tests run always. They pin the frontend notice to the exporter's wording
  and check that the paper page wires the flag to the notice.
* The browser test drives the real paper page. It serves a paper whose first item is marked
  content_removed through Playwright route interception, so no database row is written. It
  skips cleanly when the live UI stack is not running.

Run:  cd backend && python3 -m pytest tests/test_ui_takedown_notice.py -q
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
SHOTS = BACKEND.parent / "docs" / "evidence" / "final" / "phase2"


# --------------------------------------------------------------------------
# source-level — always run
# --------------------------------------------------------------------------
def _frontend_notice() -> str:
    text = (FRONTEND / "lib" / "text.ts").read_text(encoding="utf-8")
    m = re.search(r"export const REMOVED_NOTICE\s*=\s*\n?\s*'([^']*)'", text)
    assert m, "lib/text.ts does not export REMOVED_NOTICE"
    return m.group(1)


def test_on_screen_notice_is_the_exporters_sentence():
    """One sentence for every surface. If the exporter's wording changes, the screen follows."""
    from app.export.obligations import REMOVED_NOTICE as exported

    assert _frontend_notice() == exported, (
        "the paper screen and the exporters must show the same 'content removed' sentence:\n"
        f"  screen:   {_frontend_notice()!r}\n  exporter: {exported!r}"
    )


def test_paper_page_renders_the_notice_for_a_withdrawn_item():
    page = (FRONTEND / "app" / "paper" / "[id]" / "page.tsx").read_text(encoding="utf-8")
    assert "it.content_removed" in page, "the paper page never reads content_removed"
    assert "REMOVED_NOTICE" in page and 'data-testid="content-removed"' in page


def test_paper_item_type_carries_the_flag():
    types = (FRONTEND / "lib" / "types.ts").read_text(encoding="utf-8")
    block = re.search(r"export type PaperItem = \{(.*?)\n\};", types, re.S)
    assert block and "content_removed" in block.group(1)


# --------------------------------------------------------------------------
# browser — skip when the live stack is not up
# --------------------------------------------------------------------------
def _stack_up() -> tuple[bool, str]:
    try:
        urllib.request.urlopen(UI + "/login", timeout=5)
    except Exception as exc:  # noqa: BLE001
        return False, f"UI not serving at {UI} ({type(exc).__name__})"
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            p.chromium.launch().close()
    except Exception as exc:  # noqa: BLE001
        return False, f"no usable chromium ({type(exc).__name__})"
    return True, ""


_UP, _WHY = _stack_up()


@pytest.mark.skipif(not _UP, reason=_WHY or "live stack unavailable")
def test_withdrawn_item_shows_the_notice_on_the_paper_screen():
    from playwright.sync_api import sync_playwright

    notice = _frontend_notice()
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_context(viewport={"width": 1366, "height": 768}).new_page()
        page.set_default_timeout(60000)

        # log in as the seeded teacher (the UI suite's account)
        page.goto(f"{UI}/login", wait_until="networkidle")
        page.fill("#email", "teacher@school.pk")
        page.fill("#password", "physics123")
        page.click("button[type=submit]")
        page.wait_for_url(lambda u: "/login" not in u, timeout=45000)

        token = page.evaluate("localStorage.getItem('rsp_token')")
        req = urllib.request.Request(f"{API}/api/papers", headers={"Authorization": f"Bearer {token}"})
        papers = json.load(urllib.request.urlopen(req, timeout=20))
        assert papers, "the UI stack has no paper to show; generate one first"
        pid = papers[0]["id"]

        def withdraw_first_item(route):
            response = route.fetch()
            data = response.json()
            item = next(i for s in data["sections"] for i in s["items"])
            item["content_removed"] = True
            item["stem_en"] = None
            item["stem_ur"] = None
            item["options"] = []
            item["answer_en"] = None
            route.fulfill(response=response, json=data)

        page.route(re.compile(rf".*/api/papers/{pid}$"), withdraw_first_item)
        page.goto(f"{UI}/paper/{pid}", wait_until="networkidle")
        page.wait_for_selector("[data-testid=content-removed]", timeout=30000)
        found = page.locator("[data-testid=content-removed]")
        assert found.count() == 1, f"expected one withdrawn item, found {found.count()}"
        assert found.first.inner_text().strip() == notice
        found.first.scroll_into_view_if_needed()
        page.screenshot(path=str(SHOTS / "08-paper-content-removed-1366.png"))
        b.close()
