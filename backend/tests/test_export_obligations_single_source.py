"""The licence prose is written once. This test is the thing that keeps it that way.

Background — R-41, and why this file exists
-------------------------------------------
Slice 5 centralised the licence **facts** in `app/export/obligations.py` and recorded
the risk that a new export format would become a new place for them to leak. Slice 6
added a fourth provenance case (AI-generated items) and the prediction came true — but
not where anyone was watching.

The Jinja template `app/pdf/templates/paper.html` held its own copy of the About This
Paper **prose**. The DOCX and QTI, which consume the shared module, picked up the AI
disclosure immediately. The PDF did not: it went on printing

    "This paper contains no third-party dataset content. All items are original,
     authored works."

...on papers that demonstrably contained model output. Untrue, in the footer of every
page, on the one artefact a parent or a moderator actually reads.

The generalisable lesson: **centralising the facts is not enough, because it is the
words that drift.** A renderer that keeps its own sentence will keep it faithfully
forever, including on the day it becomes false. So this test greps the templates and
exporters for licence *prose* — not for identifiers — and fails the build if any is
found.

If this test fails on your change
---------------------------------
Import the sentence from `app.export.obligations` (or add a property there and import
that). Do not add an exception to the lists below, and do not move the sentence into a
config variable — that relocates the copy, it does not remove it.

Run:  cd backend && python3 -m pytest tests/test_export_obligations_single_source.py -q
"""
from __future__ import annotations

import pathlib
import re

import pytest

BACKEND = pathlib.Path(__file__).resolve().parents[1]
APP = BACKEND / "app"

# Every template and exporter that renders an artefact a school can hand out.
# `obligations.py` is deliberately NOT in this list — it is the source, and is allowed
# to contain the prose.
SCANNED = [
    APP / "pdf" / "templates" / "paper.html",
    APP / "pdf" / "renderer.py",
    APP / "export" / "docx.py",
    APP / "export" / "qti.py",
    APP / "routers" / "licenses.py",
]

#: Fragments of the binding disclosures. Finding any of these in a scanned file means
#: that file is keeping its own copy of a sentence that belongs to obligations.py.
#: Chosen to be *phrases*, not words — the word "licence" appears legitimately in
#: comments and identifiers; a sentence fragment does not.
PROSE_FRAGMENTS = [
    "Contains questions from",
    "About This Paper",
    "All items are original",
    "not board-verified",
    "third-party dataset content",
    "Tier B pools",
    "Complete licence record",
    "Tier B content:",
    "Contains AI-generated",
    "are not board questions",
    "School accepts responsibility",
    "CC-BY-4.0",
    "UrduMMLU",
]

#: Constants that must be IMPORTED, never redefined locally. Redefining one is the
#: same drift with a tidier name.
CANONICAL_CONSTANTS = [
    "TIER_A_FOOTER_ATTRIBUTION",
    "TIER_B_BADGE",
    "AI_CLAUSE",
    "LICENSES_URL",
]


def _strip_comments_and_docstrings(source: str, suffix: str) -> str:
    """Remove prose that is *about* the code, so we only scan what the code renders.

    Without this, the module docstring explaining the R-41 incident would fail the
    scan — the explanation of the bug would look like the bug.
    """
    if suffix == ".html":
        source = re.sub(r"{#.*?#}", "", source, flags=re.S)          # Jinja comments
        source = re.sub(r"<!--.*?-->", "", source, flags=re.S)       # HTML comments
        return source

    out: list[str] = []
    in_docstring: str | None = None
    for line in source.splitlines():
        stripped = line.strip()
        if in_docstring:
            if in_docstring in stripped:
                in_docstring = None
            continue
        if stripped.startswith('"""') or stripped.startswith("'''"):
            marker = stripped[:3]
            # a single-line docstring closes on the same line
            if not (stripped.endswith(marker) and len(stripped) > 3):
                in_docstring = marker
            continue
        if stripped.startswith("#"):
            continue
        out.append(line)
    return "\n".join(out)


def test_scanned_files_exist():
    """Guard against the list going stale — a missing file would silently pass."""
    missing = [str(p) for p in SCANNED if not p.exists()]
    assert not missing, f"scanned paths no longer exist: {missing}"


@pytest.mark.parametrize("path", SCANNED, ids=lambda p: p.name)
def test_no_exporter_restates_the_licence_prose(path: pathlib.Path):
    """The rule: import the sentence, do not write it again."""
    source = _strip_comments_and_docstrings(path.read_text(), path.suffix)
    found = [frag for frag in PROSE_FRAGMENTS if frag in source]
    assert not found, (
        f"{path.name} restates licence prose: {found}\n\n"
        f"These sentences live in app/export/obligations.py and must be imported, not\n"
        f"repeated. See R-41: a template that keeps its own copy of the words will keep\n"
        f"printing them after they become false."
    )


@pytest.mark.parametrize("path", SCANNED, ids=lambda p: p.name)
def test_canonical_constants_are_imported_not_redefined(path: pathlib.Path):
    """A local `TIER_B_BADGE = "..."` is the same drift wearing a tidier name."""
    source = _strip_comments_and_docstrings(path.read_text(), path.suffix)
    for name in CANONICAL_CONSTANTS:
        # A REDEFINITION is the constant on the left of an `=` (optionally annotated).
        # Passing it through as a value or keyword argument — `licenses_url=LICENSES_URL`
        # — is legitimate and must not be flagged, or the test cries wolf and gets
        # switched off.
        assignment = re.compile(rf"(?<!\w){re.escape(name)}\s*(?::[^=]+)?=(?!=)")
        for match in assignment.finditer(source):
            line_start = source.rfind("\n", 0, match.start()) + 1
            line_end = source.find("\n", match.end())
            line = source[line_start:line_end if line_end != -1 else None]
            if "import" in line:
                continue
            pytest.fail(
                f"{path.name} redefines {name} instead of importing it:\n  {line.strip()}\n\n"
                f"Import it from app.export.obligations — a local copy will drift."
            )


def test_obligations_module_actually_holds_the_prose():
    """The other half: if the source stops carrying the words, the scan is vacuous.

    A grep test that passes because nobody writes the sentence anywhere would be worse
    than no test at all.
    """
    source = (APP / "export" / "obligations.py").read_text()
    # "not board" rather than "not board questions": the latter wraps across a source
    # line, and matching the shorter phrase keeps this test about the idea, not the
    # line breaks.
    for frag in ("Contains questions from", "Tier B pools",
                 "Complete licence record", "not board", "AI-generated content"):
        assert frag in source, (
            f"obligations.py no longer contains {frag!r} — either the prose moved "
            f"somewhere it should not, or this test's fragment list is stale"
        )


def test_the_summary_lines_are_centralised():
    """Slice 6 found a second copy: qti.py's own yes/no disclosure block."""
    from app.export.obligations import Obligations

    lines = Obligations(contains_tier_a=True, contains_ai=True, ai_count=1).summary_lines
    assert any("UrduMMLU" in line for line in lines)
    assert any("Tier B" in line for line in lines)
    assert any("AI-generated" in line for line in lines)
    assert all(line.endswith(("yes", "no")) for line in lines)


def test_the_footer_is_composed_once_so_a_tier_b_paper_does_not_print_it_twice():
    """The bug the scan was written to find, asserted at the level that matters.

    Before this was centralised, `paper.html` assembled the footer itself and appended
    its own Tier B clause to a string that already contained one — so a Tier B paper
    carried the clause twice, in two different wordings. Rendering now composes it once
    in Python; this pins the result rather than the implementation.
    """
    from app.export.obligations import Obligations

    tier_b = Obligations(
        contains_tier_a=True, contains_tier_b=True, tier_b_upstreams=["Ustad 360"]
    )
    footer = tier_b.footer_attribution or ""
    assert footer.count("Tier B content") == 1, (
        f"the Tier B clause appears {footer.count('Tier B content')} times:\n  {footer}"
    )
    # and it is the canonical wording, not a paraphrase
    assert "not board-verified. School accepts responsibility." in footer

    # a paper with neither third-party tier still states the AI case, once
    ai_only = Obligations(contains_ai=True, ai_count=1)
    assert (ai_only.footer_attribution or "").count("AI-generated") == 1
