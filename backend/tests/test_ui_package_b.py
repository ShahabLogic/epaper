import os
"""Package B in the browser: the cognitive toggle, the review queue, and the provenance badges.

Source-level invariants always run. Browser checks skip cleanly when the live stack or a
chromium binary is absent, the same way test_ui_generator does, so a missing browser is
never a red suite.
Run:  cd backend && python3 -m pytest tests/test_ui_package_b.py -q
"""
import json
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
PRINCIPAL = ("principal@school.pk", "principal123")
NO_SPEC_TIP = "This pattern has no published cognitive spec — using chapter-only selection"
INFERRED_TIP = ("We mapped this question to a cognitive level using our own classifier. "
                "The source document does not specify a level.")


def _src(rel: str) -> str:
    return (FRONTEND / rel).read_text(encoding="utf-8")


# ---- source-level invariants: always run -------------------------------------------

def test_toggle_is_disabled_with_the_tooltip_for_patterns_without_a_spec():
    dash = _src("app/dashboard/page.tsx")
    assert NO_SPEC_TIP in dash, "the disabled toggle must say why, in the owner's words"
    assert "disabled={!cogAvailable}" in dash
    assert "title={cogAvailable ? undefined : NO_SPEC_TOOLTIP}" in dash
    assert "cognitive_spec" in dash and "match_cognitive: true" in dash


def test_toggle_payload_never_reaches_the_api_for_a_pattern_without_a_spec():
    dash = _src("app/dashboard/page.tsx")
    assert "?.cognitive_spec" in dash.split("const onGenerate")[1].split("}, [")[0], (
        "a stale 'on' state must be gated on the selected pattern having a spec, or the API 422s")


def test_inferred_badge_wording_and_tooltip_are_the_owner_text():
    badge = _src("components/slo-provenance.tsx")
    assert "Inferred SLO · not board-certified" in badge
    assert INFERRED_TIP in badge
    assert "border-amber-300 bg-amber-100" in badge, "inferred is amber, always"


def test_the_review_page_mounts_the_tagging_queue_and_the_paper_page_shows_the_report():
    review = _src("app/admin/review/page.tsx")
    assert "<SloTaggingPanel />" in review
    paper = _src("app/paper/[id]/page.tsx")
    assert 'data-testid="cognitive-report"' in paper
    assert 'data-testid="cognitive-section-note"' in paper
    qb = _src("app/question-bank/page.tsx")
    assert "SloProvenanceBadge" in qb


def test_the_panel_never_writes_the_bank():
    """Owner's rule: confirm/override/skip change a proposal, never the seed. The panel must
    not call the commit path, and the commit path must not be exposed to the UI at all."""
    panel = _src("components/slo-tagging-panel.tsx")
    assert "/slo-tagging/commit" not in panel and "api.sloCommit" not in panel
    assert "api.sloDecide" in panel, "the panel acts on proposals only"
    api_src = _src("lib/api.ts")
    assert "slo-tagging/commit" not in api_src


# ---- browser checks -----------------------------------------------------------------

def _stack_ready():
    try:
        urllib.request.urlopen(UI + "/login", timeout=5)
        req = urllib.request.Request(API + "/api/health")
        urllib.request.urlopen(req, timeout=5)
    except Exception as exc:  # noqa: BLE001
        return False, f"live stack unavailable ({type(exc).__name__})"
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch()
            b.close()
    except Exception as exc:  # noqa: BLE001
        return False, f"no usable chromium binary ({type(exc).__name__})"
    return True, ""


_READY = _stack_ready()
needs_browser = pytest.mark.skipif(not _READY[0], reason=_READY[1] or "live stack unavailable")


def _browser(width=1366, height=768):
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    b = pw.chromium.launch()
    page = b.new_context(viewport={"width": width, "height": height}).new_page()
    page.set_default_timeout(60000)
    return pw, b, page


def _login(page, account):
    page.goto(f"{UI}/login", wait_until="networkidle")
    page.fill("#email", account[0])
    page.fill("#password", account[1])
    page.click("button[type=submit]")
    page.wait_for_url(lambda u: "/login" not in u, timeout=45000)
    page.wait_for_load_state("networkidle")


@needs_browser
def test_toggle_follows_the_selected_pattern():
    pw, b, page = _browser()
    try:
        _login(page, TEACHER)
        page.goto(f"{UI}/dashboard", wait_until="networkidle")
        page.wait_for_timeout(1500)
        page.locator("div[role=radio]", has_text="60 theory").first.click()
        page.wait_for_timeout(500)
        toggle = page.get_by_label("Match cognitive quotas (SLO)")
        assert toggle.is_disabled(), "a pattern with no spec must not offer matching"
        label = page.locator("label[title]", has_text="Match cognitive quotas")
        assert label.get_attribute("title") == NO_SPEC_TIP, "the disabled toggle carries the owner's tooltip"
        page.locator("div[role=radio]", has_text="65 theory").first.click()
        page.wait_for_timeout(500)
        assert toggle.is_enabled(), "the SLO pattern carries the TOS split, so the toggle is on offer"
        toggle.check()
        page.wait_for_timeout(300)
        bar = page.locator("[data-testid=cognitive-balance]")
        assert bar.count() == 1
        assert "K 7 · U 15 · A 5" in bar.inner_text(), "requested K/U/A totals across A, B and C"
        page.screenshot(path=str(BACKEND.parent / "docs/evidence/ui-walk/pkg-b-toggle-slo-1366.png"),
                        full_page=False)
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_review_queue_renders_inferred_badges_and_the_untagged_list():
    pw, b, page = _browser(width=1366, height=768)
    try:
        _login(page, PRINCIPAL)
        page.goto(f"{UI}/admin/review", wait_until="networkidle")
        page.wait_for_timeout(1500)
        panel = page.locator("[data-testid=slo-tagging-panel]")
        assert panel.count() == 1
        assert "Inferred SLO · not board-certified" in panel.inner_text()
        badge = page.locator("[data-slo-source=inferred]").first
        assert badge.get_attribute("title") == INFERRED_TIP
        assert page.locator("[data-testid=queue-row]").count() > 0
        page.locator("[data-testid=tab-ambiguous]").click()
        page.wait_for_timeout(600)
        assert "Untagged is not the same as wrongly tagged" in panel.inner_text()
        page.locator("[data-testid=slo-tagging-panel]").screenshot(
            path=str(BACKEND.parent / "docs/evidence/ui-walk/pkg-b-review-untagged-1366.png"))
        page.locator("[data-testid=tab-tier_a]").click()
        page.wait_for_timeout(600)
        page.locator("[data-testid=slo-tagging-panel]").screenshot(
            path=str(BACKEND.parent / "docs/evidence/ui-walk/pkg-b-review-tier-a-1366.png"))
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_generating_with_matching_shows_the_shortfall_on_the_paper_page():
    """The honest starting state: no tags are committed yet, so every section falls back, and
    the paper page must say so in words, not leave the teacher to infer it from the numbers."""
    pw, b, page = _browser()
    try:
        _login(page, TEACHER)
        page.goto(f"{UI}/dashboard", wait_until="networkidle")
        page.wait_for_timeout(1500)
        page.locator("div[role=radio]", has_text="65 theory").first.click()
        page.wait_for_timeout(400)
        page.get_by_label("Match cognitive quotas (SLO)").check()
        page.wait_for_timeout(300)
        page.get_by_role("button", name="Generate paper").first.click()
        page.wait_for_url(lambda u: "/paper/" in u, timeout=60000)
        page.wait_for_load_state("networkidle")
        panel = page.locator("[data-testid=cognitive-report]")
        # The report is fetched after the page loads; networkidle can pass before it renders
        # on a busy machine, so wait for the element instead of counting it immediately.
        panel.wait_for(state="visible", timeout=30000)
        assert panel.count() == 1
        text = panel.inner_text()
        assert "Section A: requested K=3/U=7/A=2" in text
        assert "fell back to any-level" in text or "delivered K=3/U=7/A=2 — OK" in text
        assert page.locator("[data-testid=cognitive-row]").count() == 3
        page.locator("[data-testid=cognitive-report]").screenshot(
            path=str(BACKEND.parent / "docs/evidence/ui-walk/pkg-b-paper-cognitive-report-1366.png"))
    finally:
        b.close()
        pw.stop()
