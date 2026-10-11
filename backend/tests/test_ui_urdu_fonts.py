import os
"""Urdu must render in Nastaliq everywhere — not just on the question stem.

The defect this module exists to keep dead: the question bank set Urdu question
stems in Noto Nastaliq Urdu but left the answer options to the system sans-serif,
because the stem's renderer asked "is this Urdu?" and the option's renderer did
not. Both had their own copy of the same regex. The copies drifted, and one of
them stopped being applied — 117 of 165 Urdu elements on the page were falling
back, including all four options of every Urdu-only question.

For Urdu this is not a typographic nit. Nastaliq is a sloping, heavily ligatured
script; a sans-serif fallback that merely *has* Arabic coverage renders it with
the wrong letterforms and broken joins. A teacher reading their own question bank
sees the stem in Urdu and the answers in something that is not.

Two kinds of test, deliberately:

* the source-level ones run **always**, on every `pytest` invocation, with no
  browser and no server. They pin the two invariants that caused the bug: one
  definition of "this is Urdu", and every option renderer using it.
* the browser ones drive the real UI and skip cleanly when Playwright, its
  browser binary, or the UI server is unavailable — so this module never turns a
  missing browser into a red suite.

Run:  cd backend && python3 -m pytest tests/test_ui_urdu_fonts.py -q
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

BACKEND = Path(__file__).resolve().parent.parent
FRONTEND = BACKEND.parent / "frontend"

# Every surface that prints the text of an answer option.
OPTION_SURFACES = (
    "app/question-bank/page.tsx",
    "app/admin/review/page.tsx",
    "app/paper/[id]/page.tsx",
)


# --------------------------------------------------------------------------
# source-level invariants — always run, no browser required
# --------------------------------------------------------------------------
def _source(name: str) -> str:
    return (FRONTEND / name).read_text(encoding="utf-8")


def _frontend_sources():
    """Every .ts/.tsx file under frontend/app, components and lib."""
    out = {}
    for sub in ("app", "components", "lib"):
        for f in (FRONTEND / sub).rglob("*.ts*"):
            out[str(f.relative_to(FRONTEND))] = f.read_text(encoding="utf-8")
    return out


def test_urdu_detector_is_defined_exactly_once():
    """Two copies of the regex is how the option chips lost their font.

    The bug was not a missing font; it was two files each declaring
    `const isUrdu = ...` and only one of them being used at the option render
    site. One definition, imported, cannot drift.
    """
    defs = []
    for rel, text in _frontend_sources().items():
        for m in re.finditer(r"(?:const|function)\s+isUrdu\b", text):
            defs.append(f"{rel}:{m.group(0)}")
    assert len(defs) == 1, (
        "isUrdu must have exactly one definition so every surface makes the same "
        f"font decision. Found {len(defs)}: {defs}"
    )
    assert defs[0].startswith("lib/text.ts"), (
        f"the single isUrdu definition belongs in lib/text.ts, found {defs[0]}"
    )


@pytest.mark.parametrize("surface", OPTION_SURFACES)
def test_option_renderers_wrap_urdu_text_in_the_nastaliq_span(surface):
    """Every option renderer must decide per-option whether the text is Urdu.

    Pinned at source level so the fix cannot be silently reformatted away. This
    is the assertion that would have failed before the fix: the question bank
    printed `({o.label}) {clean(o.text)}` with no detector applied.
    """
    text = _source(surface)
    assert "urdu inline-block" in text, (
        f"{surface} prints answer options without applying the Nastaliq class to "
        "Urdu option text. Urdu options would fall back to the system sans-serif."
    )
    assert re.search(r"isUrdu\(\s*o\.text\s*\)", text), (
        f"{surface} does not test each option with isUrdu(o.text), so it cannot "
        "tell Urdu options from English ones."
    )


def test_urdu_css_class_resolves_to_the_nastaliq_family():
    """.urdu must name the Nastaliq family, or every caller above is theatre."""
    css = _source("app/globals.css")
    block = re.search(r"\.urdu\s*\{(.*?)\}", css, re.S)
    assert block, "globals.css has no .urdu rule"
    assert "Nastaliq" in block.group(1), (
        f".urdu does not set the Nastaliq family: {block.group(1).strip()}"
    )


# --------------------------------------------------------------------------
# browser-level checks — skip cleanly when the UI cannot be driven
# --------------------------------------------------------------------------
UI = os.getenv("PAPERDESK_UI_URL", "http://127.0.0.1:3001")


API = os.getenv("PAPERDESK_API_URL", "http://127.0.0.1:8001")
SEED_ACCOUNT = ("teacher@school.pk", "physics123")


def _api_token():
    """A real token from the live API, or None if the API is not serving."""
    import json
    import urllib.request

    req = urllib.request.Request(
        f"{API}/api/auth/login",
        data=json.dumps({"email": SEED_ACCOUNT[0], "password": SEED_ACCOUNT[1]}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)["access_token"]


def _stack_ready():
    """Is the whole live stack usable, not merely listening?

    These tests drive the seeded database through the UI, so they need more than
    a port being open: the API has to accept the seed account, and the bank has
    to have questions in it. The canonical suite command is
    `rm -f slice1.db && pytest tests/ -q`, which every other module survives
    because each builds its own temporary database — but deleting the file out
    from under a running uvicorn leaves the *live* server writing to a
    read-only handle. Checking liveness properly turns that from three red tests
    into three honest skips, and keeps the suite green however it is invoked.
    """
    import json
    import urllib.request

    try:
        urllib.request.urlopen(UI + "/login", timeout=5)
        token = _api_token()
        req = urllib.request.Request(
            f"{API}/api/questions?limit=5", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=10) as r:
            if len(json.load(r)) == 0:
                return False, "the seeded question bank is empty"
    except Exception as exc:  # noqa: BLE001 - any infrastructure failure means skip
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


def _needs_browser():
    return pytest.mark.skipif(not ready(), reason=_REASON or "live stack unavailable")


needs_browser = _needs_browser()

SCAN_URDU = r"""() => {
  const ur = /[\u0600-\u06ff]/;
  const els = [...document.querySelectorAll('*')].filter(
    e => e.children.length === 0 && ur.test(e.textContent || ''));
  const byFont = {};
  els.forEach(e => {
    const f = getComputedStyle(e).fontFamily.split(',')[0].replace(/"/g, '').trim();
    byFont[f] = (byFont[f] || 0) + 1;
  });
  const offenders = els.filter(e => !/Nastaliq/i.test(getComputedStyle(e).fontFamily))
    .slice(0, 8)
    .map(e => ({cls: (e.className || '').toString().slice(0, 50),
                font: getComputedStyle(e).fontFamily.slice(0, 45),
                txt: (e.textContent || '').trim().slice(0, 40)}));
  return {total: els.length, byFont: byFont, offenders: offenders};
}"""

MEASURE_IN = r"""(text) => {
  const stem = document.querySelector('p.urdu');
  const opt = document.querySelector('li span.urdu');
  if (!stem || !opt) return null;
  const c = document.createElement('canvas').getContext('2d');
  c.font = getComputedStyle(stem).font;
  const wStem = c.measureText(text).width;
  c.font = getComputedStyle(opt).font;
  const wOpt = c.measureText(text).width;
  return {stemFont: getComputedStyle(stem).font,
          optFont: getComputedStyle(opt).font,
          wStem: Math.round(wStem * 100) / 100,
          wOpt: Math.round(wOpt * 100) / 100};
}"""


def _login(page, email, password):
    page.goto(f"{UI}/login", wait_until="networkidle")
    page.fill("#email", email)
    page.fill("#password", password)
    page.click("button[type=submit]")
    page.wait_for_url(lambda u: "/login" not in u, timeout=45000)
    page.wait_for_load_state("networkidle")


def _browser():
    from playwright.sync_api import sync_playwright

    pw = sync_playwright().start()
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1366, "height": 768})
    page = ctx.new_page()
    page.set_default_timeout(60000)
    return pw, b, page


@needs_browser
def test_every_urdu_element_on_the_question_bank_renders_in_nastaliq():
    """Not one Urdu-bearing element on /question-bank may use the fallback.

    Before the fix this counted 48 Nastaliq and 117 fallback. The check is
    deliberately all-elements rather than a sample: a single missed option chip
    is invisible in a spot check and obvious to the teacher who owns the row.
    """
    pw, b, page = _browser()
    try:
        _login(page, *SEED_ACCOUNT)
        page.goto(f"{UI}/question-bank", wait_until="networkidle")
        page.wait_for_timeout(2500)
        scan = page.evaluate(SCAN_URDU)
        assert scan["total"] > 0, "no Urdu content on the page — seed is wrong"
        assert scan["offenders"] == [], (
            f"{len(scan['offenders'])} Urdu element(s) render in the fallback font:\n"
            + "\n".join(f"  {o['cls']} | {o['font']} | {o['txt']}" for o in scan["offenders"])
        )
        nastaliq = sum(v for k, v in scan["byFont"].items() if "Nastaliq" in k)
        assert nastaliq == scan["total"], (
            f"{scan['total'] - nastaliq}/{scan['total']} Urdu elements are not Nastaliq: "
            f"{scan['byFont']}"
        )
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_urdu_option_text_measures_the_same_as_urdu_stem_text():
    """The same string must advance identically in a stem and in an option.

    This is the check that catches a partial fix: a class that is *present* but
    resolves to a different size or family still measures differently. It uses
    each element's own computed font shorthand, so both size and family must
    agree.
    """
    pw, b, page = _browser()
    try:
        _login(page, *SEED_ACCOUNT)
        page.goto(f"{UI}/question-bank", wait_until="networkidle")
        page.wait_for_timeout(2500)
        m = page.evaluate(MEASURE_IN, "اوہم میٹر")
        assert m, "expected both a Urdu stem (p.urdu) and a Urdu option (li span.urdu)"
        assert "Nastaliq" in m["stemFont"] and "Nastaliq" in m["optFont"], (
            f"stem font {m['stemFont']!r} / option font {m['optFont']!r}"
        )
        assert m["wStem"] == m["wOpt"], (
            f"the same Urdu string advances {m['wStem']}px in a stem but {m['wOpt']}px "
            f"in an option — different font or size ({m['stemFont']} vs {m['optFont']})"
        )
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_sharing_the_detector_did_not_regress_the_paper_preview():
    """The paper preview was already correct; folding in one detector must keep it so.

    Both pages previously declared their own isUrdu. This guards the page that
    was right before the refactor, because a shared helper is only an improvement
    if it does not cost the working surface its correctness.
    """
    import json
    import urllib.request

    pw, b, page = _browser()
    try:
        _login(page, *SEED_ACCOUNT)
        token = _api_token()
        req = urllib.request.Request(
            f"{API}/api/papers/generate",
            data=json.dumps({"pattern_code": "PB-BISE-C9-PHY",
                             "school_name": "Demo School",
                             "session_label": "urdu font test", "seed": 7}).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {token}"})
        paper_id = json.load(urllib.request.urlopen(req, timeout=60))["id"]

        page.goto(f"{UI}/paper/{paper_id}", wait_until="networkidle")
        page.wait_for_timeout(2000)
        scan = page.evaluate(SCAN_URDU)
        assert scan["total"] > 0, "paper preview shows no Urdu — wrong pattern or seed"
        assert scan["offenders"] == [], (
            f"paper preview regressed: {scan['offenders']}"
        )
    finally:
        b.close()
        pw.stop()


# --------------------------------------------------------------------------
# Phase 3 (final turn): every Urdu surface, the font actually loaded, one family
# --------------------------------------------------------------------------
PAPER_LIST_JS = r"""async () => {
  const token = localStorage.getItem('rsp_token');
  const r = await fetch('/api/papers', {headers: {Authorization: 'Bearer ' + token}});
  return r.ok ? (await r.json()).map(p => p.id) : [];
}"""


def _first_paper_id(page):
    ids = page.evaluate(PAPER_LIST_JS)
    assert ids, "the UI stack has no paper; generate one before running this test"
    return ids[0]


@needs_browser
def test_every_urdu_element_on_the_paper_screen_renders_in_nastaliq():
    pw, b, page = _browser()
    try:
        _login(page, *SEED_ACCOUNT)
        pid = _first_paper_id(page)
        page.goto(f"{UI}/paper/{pid}", wait_until="networkidle")
        page.wait_for_timeout(2000)
        scan = page.evaluate(SCAN_URDU)
        assert scan["total"] > 0, "no Urdu on the paper screen — seed is wrong"
        assert scan["offenders"] == [], f"fallback font on the paper screen: {scan['offenders']}"
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_every_urdu_element_on_the_review_screen_renders_in_nastaliq():
    """/admin/review: the scan runs whatever Urdu the queue shows (the duplicate pairs are
    English today, so the count may be zero; the assertion then holds vacuously and the test
    reports it)."""
    pw, b, page = _browser()
    try:
        _login(page, "principal@school.pk", "principal123")
        page.goto(f"{UI}/admin/review", wait_until="networkidle")
        page.wait_for_timeout(2000)
        scan = page.evaluate(SCAN_URDU)
        assert scan["offenders"] == [], f"fallback font on the review screen: {scan['offenders']}"
        print(f"/admin/review Urdu elements scanned: {scan['total']}")
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_the_nastaliq_font_file_actually_loads_in_the_browser():
    """A @font-face rule that never fetches the file falls back silently. Check the FontFace."""
    pw, b, page = _browser()
    try:
        _login(page, *SEED_ACCOUNT)
        page.goto(f"{UI}/question-bank", wait_until="networkidle")
        page.wait_for_timeout(1500)
        state = page.evaluate(
            """async () => {
              await document.fonts.ready;
              const faces = [...document.fonts].filter(f => f.family.replace(/["']/g, '') === 'Nastaliq');
              return {faces: faces.map(f => f.status), check: document.fonts.check('16px Nastaliq')};
            }""")
        assert state["faces"], "no @font-face named Nastaliq is registered"
        assert "loaded" in state["faces"], f"Nastaliq @font-face did not load: {state['faces']}"
        assert state["check"] is True
    finally:
        b.close()
        pw.stop()


@needs_browser
def test_urdu_stem_and_option_chip_share_one_font_family_on_the_paper_screen():
    pw, b, page = _browser()
    try:
        _login(page, *SEED_ACCOUNT)
        pid = _first_paper_id(page)
        page.goto(f"{UI}/paper/{pid}", wait_until="networkidle")
        page.wait_for_timeout(2000)
        fams = page.evaluate(
            """() => {
              const stem = document.querySelector('p.urdu');
              const opt = document.querySelector('li span.urdu');
              return {stem: stem ? getComputedStyle(stem).fontFamily : null,
                      opt: opt ? getComputedStyle(opt).fontFamily : null};
            }""")
        assert fams["stem"] and fams["opt"], f"need both a Urdu stem and a Urdu option chip: {fams}"
        assert fams["stem"] == fams["opt"], f"stem {fams['stem']!r} != option {fams['opt']!r}"
    finally:
        b.close()
        pw.stop()
