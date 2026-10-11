import os
"""The pattern picker must actually pick the pattern, and be reachable to do it in.

Two defects, both invisible from the server side, which is why they survived
every backend test:

1. **`onGenerate` never saw the selected pattern.** It is a `useCallback` whose
   dependency array omitted `selected`, so React kept handing the button the
   closure from first render, where `selected` was still null. The fallback
   `selected ?? patterns[0].code` then generated the default pattern every time.
   The cards highlighted correctly and `aria-checked` was accurate, so the UI
   agreed with the teacher while the API quietly disagreed with both. Selecting
   the 65-mark SLO pattern produced a 60-mark paper.

2. **The Generate button sat 2.2 screens down on a 1366×768 laptop.** All three
   pattern cards rendered their full provenance — section table, authority note,
   basis, sources — permanently expanded, whether or not anyone was reading
   them. Most teachers are on laptops.

Same split as the Urdu module: source-level invariants that always run, and
browser checks that skip cleanly when the live stack or a chromium binary is
absent, so this never turns a missing browser into a red suite.

Run:  cd backend && python3 -m pytest tests/test_ui_generator.py -q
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
SEED_ACCOUNT = ("teacher@school.pk", "physics123")

# The three seeded patterns and the theory marks each must produce.
EXPECTED_PATTERNS = [
    ("PB-BISE-C9-PHY", 60),
    ("PB-BISE-C9-PHY-SLO", 65),
    ("CUSTOM-C9-PHY-ALT", 51),
]


def _source(name: str) -> str:
    return (FRONTEND / name).read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# source-level invariants — always run
# --------------------------------------------------------------------------
def test_onGenerate_rebuilds_when_the_selection_changes():
    """The stale closure that made every pattern the default pattern.

    `useCallback` caches across renders, so a value it reads but does not list
    as a dependency is frozen at its first-render value. `selected` was read and
    not listed, so the Generate button sent `patterns[0]` forever. This guards
    the dependency array directly, because the symptom (wrong marks) is one a
    reader would never think to connect to a missing array entry.
    """
    src = _source("app/dashboard/page.tsx")
    m = re.search(
        r"const onGenerate\s*=\s*useCallback\((.*?)\},\s*\[([^\]]*)\]\)", src, re.S)
    assert m, "could not locate the onGenerate useCallback in app/dashboard/page.tsx"
    deps = [d.strip() for d in m.group(2).split(",") if d.strip()]
    assert "selected" in deps, (
        f"`selected` is read inside onGenerate but missing from its dependency "
        f"array {deps}. React will keep serving the first-render closure and the "
        "Generate button will send the default pattern regardless of selection."
    )


def test_pattern_selection_and_expansion_are_separate_states():
    """Selecting a pattern and opening its detail must not be the same state.

    Folding them together is what put the Generate button below the fold: a
    "selected" card had to render everything. They are different questions —
    which pattern will I use, and am I reading its provenance right now.
    """
    src = _source("app/dashboard/page.tsx")
    assert re.search(r"const \[selected, setSelected\] = useState", src), \
        "no `selected` state"
    assert re.search(r"const \[expanded, setExpanded\] = useState", src), \
        "no `expanded` state — selection and expansion have been collapsed into " \
        "one state again, which re-burys the Generate button"


# --------------------------------------------------------------------------
# browser checks — skip when the live stack cannot be driven
# --------------------------------------------------------------------------
def _api_token():
    req = urllib.request.Request(
        f"{API}/api/auth/login",
        data=json.dumps({"email": SEED_ACCOUNT[0], "password": SEED_ACCOUNT[1]}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)["access_token"]


def _stack_ready():
    """Live UI, live API, seeded bank, working chromium — or skip."""
    try:
        urllib.request.urlopen(UI + "/login", timeout=5)
        token = _api_token()
        req = urllib.request.Request(
            f"{API}/api/patterns", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=10) as r:
            if len(json.load(r)) < len(EXPECTED_PATTERNS):
                return False, "fewer patterns seeded than this module expects"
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


def _browser(width=1366, height=768):
    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": width, "height": height})
    page = ctx.new_page()
    page.set_default_timeout(60000)
    return pw, b, page


def _login(page):
    page.goto(f"{UI}/login", wait_until="networkidle")
    page.fill("#email", SEED_ACCOUNT[0])
    page.fill("#password", SEED_ACCOUNT[1])
    page.click("button[type=submit]")
    page.wait_for_url(lambda u: "/login" not in u, timeout=45000)
    page.wait_for_load_state("networkidle")


def _generator(page):
    page.goto(f"{UI}/dashboard", wait_until="networkidle")
    page.wait_for_timeout(1800)


FLAGS = "() => [...document.querySelectorAll('div[role=radio]')].map(c => c.getAttribute('aria-expanded'))"


@needs_browser
def test_all_pattern_cards_start_collapsed():
    """Default state is collapsed — that is what keeps the button on screen."""
    pw, b, page = _browser()
    try:
        _login(page)
        _generator(page)
        flags = page.evaluate(FLAGS)
        assert len(flags) == len(EXPECTED_PATTERNS), f"expected 3 patterns, got {len(flags)}"
        assert set(flags) == {"false"}, f"cards open on load: {flags}"
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_selecting_a_card_opens_it_and_closes_the_previous_one():
    """An accordion: opening one pattern closes the one you were reading."""
    pw, b, page = _browser()
    try:
        _login(page)
        _generator(page)
        cards = page.locator('div[role="radio"]')
        cards.nth(1).click()
        page.wait_for_timeout(500)
        assert page.evaluate(FLAGS) == ["false", "true", "false"]
        cards.nth(2).click()
        page.wait_for_timeout(500)
        assert page.evaluate(FLAGS) == ["false", "false", "true"], \
            "opening a third card left the previous one expanded"
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_generate_button_is_reachable_without_scrolling_on_a_laptop():
    """A2: at 1366×768 the primary action must be on the first screen.

    It was at y=1691 against a 768px viewport — 2.2 screens of scrolling before
    a teacher could generate anything.
    """
    pw, b, page = _browser()
    try:
        _login(page)
        _generator(page)
        y = page.evaluate("""() => {
          const btn = [...document.querySelectorAll('button')]
            .find(b => /Generate paper/.test(b.textContent || ''));
          return btn ? Math.round(btn.getBoundingClientRect().top + window.scrollY) : null;
        }""")
        assert y is not None, "Generate button not found"
        assert y < 768, f"Generate button at y={y}, needs scrolling at 1366x768"
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_a_platform_administrator_is_redirected_off_the_teacher_workspace():
    """A3: /dashboard must not render for a SuperAdmin, and must not 403.

    Every endpoint that page reads is school-scoped, so a platform administrator
    — who has no school by design — got a form that could not be submitted and
    five 403s on every visit. The API was right to refuse; the page should not
    have asked.
    """
    pw, b, page = _browser()
    refused = []
    page.on("response", lambda r: refused.append((r.status, r.url))
            if r.status >= 400 and "_rsc" not in r.url else None)
    try:
        page.goto(f"{UI}/login", wait_until="networkidle")
        page.fill("#email", "super@paperdesk.pk")
        page.fill("#password", "super123")
        page.click("button[type=submit]")
        page.wait_for_url(lambda u: "/login" not in u, timeout=45000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1200)
        assert "/super" in page.url, f"SuperAdmin landed on {page.url}, expected /super"

        # and arriving deliberately, by URL rather than by login
        refused.clear()
        page.goto(f"{UI}/dashboard", wait_until="networkidle")
        page.wait_for_timeout(2000)
        assert "/super" in page.url, (
            f"/dashboard rendered for a SuperAdmin at {page.url} instead of "
            "redirecting to /super"
        )
        assert not refused, f"SuperAdmin visit produced refusals: {refused}"
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_a_teacher_still_gets_the_workspace():
    """The SuperAdmin redirect must not catch everyone else on the way past."""
    pw, b, page = _browser()
    try:
        _login(page)
        _generator(page)
        assert "/dashboard" in page.url, f"teacher was redirected to {page.url}"
        assert page.locator('div[role="radio"]').count() == len(EXPECTED_PATTERNS)
    finally:
        b.close()
        pw.stop()


@needs_browser
@pytest.mark.parametrize("index,code,marks", [
    (i, c, m) for i, (c, m) in enumerate(EXPECTED_PATTERNS)
])
def test_each_selected_pattern_generates_its_own_paper(index, code, marks):
    """The regression the dependency bug caused: all three produced 60 marks.

    Asserts both halves — the request body names the pattern that was picked,
    and the resulting paper carries that pattern's marks. Checking only the
    request would have passed while the UI showed the wrong card.
    """
    pw, b, page = _browser()
    sent = []
    page.on("request", lambda r: sent.append(json.loads(r.post_data or "{}"))
            if "/api/papers/generate" in r.url and r.method == "POST" else None)
    try:
        _login(page)
        _generator(page)
        page.locator('div[role="radio"]').nth(index).click()
        page.wait_for_timeout(500)
        page.locator("button", has_text="Generate paper").first.click()
        page.wait_for_url(lambda u: "/paper/" in u, timeout=60000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        assert sent and sent[-1].get("pattern_code") == code, (
            f"picked card {index} but the API was asked for "
            f"{sent[-1].get('pattern_code') if sent else 'nothing'!r}, expected {code!r}"
        )
        text = page.inner_text("body")
        m = re.search(r"(\d+)\s*theory marks", text)
        assert m, f"paper page does not state its marks: {text[:200]!r}"
        assert int(m.group(1)) == marks, (
            f"selected {code} ({marks} marks) but the paper came out as "
            f"{m.group(1)} marks — the selection is not reaching the generator"
        )
    finally:
        b.close()
        pw.stop()


def test_the_sticky_bar_only_renders_when_a_pattern_is_selected():
    """A bar that offers to generate nothing is noise on arrival.

    Gated on `selectedPattern`, so it appears once there is a choice to act on
    and disappears the moment that choice is cleared.
    """
    src = (FRONTEND / "app/dashboard/page.tsx").read_text(encoding="utf-8")
    assert "selectedPattern &&" in src, (
        "the sticky action bar renders unconditionally; gate it on "
        "`selectedPattern`"
    )
    # and the page must reserve its room, or the last card is unreachable
    assert "STICKY_H" in src and "paddingBottom: STICKY_H" in src, (
        "the sticky bar is fixed but the page reserves no bottom padding for it"
    )


@needs_browser
def test_generate_button_is_reachable_with_card_expanded():
    """A2, with the card open.

    Collapsing the cards brought the button to y=745 in the default view. But
    the natural order is pick a pattern, open it to check where its numbers came
    from, then generate — and an open card pushed the button back to y=1037, off
    the bottom of a 1366x768 laptop screen.
    """
    pw, b, page = _browser()
    try:
        _login(page)
        _generator(page)
        page.locator('div[role="radio"]').nth(1).click()  # selects and expands
        page.wait_for_timeout(800)
        assert page.locator('div[role="radio"]').nth(1).get_attribute(
            "aria-expanded") == "true", "card did not expand"
        box = page.get_by_role("button", name="Generate paper").last.bounding_box()
        assert box is not None, "Generate button has no hit area"
        assert box["y"] >= 0 and box["y"] + box["height"] <= 768, (
            f"Generate sits at y={box['y']:.0f}-{box['y'] + box['height']:.0f} "
            "with a card expanded: outside the 1366x768 viewport"
        )
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_clearing_the_selection_removes_the_bar_and_disables_generate():
    """`selected ?? patterns[0].code` would quietly generate the first pattern in
    the list, which is not necessarily the default one. With nothing chosen we
    say so and disable, rather than picking on the teacher's behalf."""
    pw, b, page = _browser()
    try:
        _login(page)
        _generator(page)
        page.get_by_role("button", name="Clear").click()
        page.wait_for_timeout(700)
        assert page.locator("[data-testid=sticky-action-bar]").count() == 0, (
            "the bar outlived the selection it exists to act on"
        )
        assert page.get_by_role("button", name="Generate paper").first.is_disabled(), (
            "Generate stays enabled with no pattern selected, so clicking it "
            "silently generates patterns[0] rather than the default"
        )
    finally:
        b.close()
        pw.stop()
