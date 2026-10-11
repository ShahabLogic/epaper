"""Provenance badges — the ONE vocabulary used by the UI, the API and the PDF.

The vocabulary is fixed by product decision and must not drift:

    [Authored]
    [Board past paper · <board> · <year> · <session>]
    [Model paper · <board> · <year> · <session>]
    [CC-BY-4.0 · <dataset>]
    [Teacher-imported · <school>]
    [AI-generated · unverified]
    [Quarantined · third-party]
    [Superseded scheme]

Every badge carries a `tooltip` explaining what it means and, where the item has one,
a `link` to the source document or licence. `badge_for_question()` is the single place
that decides which badge an item wears; `badge_for_pattern()` does the same for a board
scheme. Keep this file dependency-free: the PDF renderer, the API and the tests all
import it.
"""
from __future__ import annotations

from typing import Any, Optional

# --------------------------------------------------------------------------- vocabulary
AUTHORED = "Authored"
BOARD_PAST_PAPER = "Board past paper"
MODEL_PAPER = "Model paper"          # MEGA-TURN #5: board model papers, distinct from past papers
CC_BY = "CC-BY-4.0"
TEACHER_IMPORTED = "Teacher-imported"
AI_GENERATED = "AI-generated"
QUARANTINED = "Quarantined"
SUPERSEDED = "Superseded scheme"

TOOLTIPS = {
    AUTHORED: (
        "Original material written for this question bank. Author-owned; free to edit, "
        "reuse and print, and not subject to any external licence."
    ),
    MODEL_PAPER: (
        "A model paper published by the board as a sample of the examination format. It shows "
        "the paper's style and mark distribution, not an actual examination paper. Taken from "
        "the board's own publication; check the board's terms before reuse."
    ),
    BOARD_PAST_PAPER: (
        "Taken from a published board examination paper or its official model paper. "
        "Past papers are a grey area under the Copyright Ordinance 1962 — treat as "
        "reference material and cite the board and year."
    ),
    CC_BY: (
        "Distributed under the Creative Commons Attribution 4.0 licence. Reuse is "
        "permitted with attribution; the licence covers the dataset packaging, which "
        "may not extend to the underlying board questions. See /licenses."
    ),
    TEACHER_IMPORTED: (
        "Uploaded by a teacher at this school. It is visible only to this school and "
        "has not been reviewed by anyone else — check it before printing."
    ),
    AI_GENERATED: (
        "Produced by a language model and not verified by a teacher. Check the answer "
        "before it reaches a student."
    ),
    QUARANTINED: (
        "Third-party content kept out of the bank until the school accepts the Tier B "
        "liability disclaimer. Not board-verified. See /licenses and the Tier B panel."
    ),
    SUPERSEDED: (
        "This item or scheme comes from an examination scheme that has since been "
        "replaced. It is kept for reference; check which scheme is current before use."
    ),
}


def _badge(label: str, link: Optional[str] = None, **extra: Any) -> dict:
    """One badge. `secondary` carries extra obligations (e.g. a licence on a board item)."""
    # labels are parametrised ("Board past paper · FBISE · 2024"), so look the
    # explanation up by the base word before the first separator
    out = {
        "label": label,
        "tooltip": TOOLTIPS.get(label.split(" · ")[0], ""),
        "link": link,
        "secondary": [],
    }
    out.update(extra)
    return out


def _cc_by_badge(q) -> Optional[dict]:
    license_ = (getattr(q, "license", "") or "").upper()
    if not license_.startswith("CC-BY"):
        return None
    dataset = getattr(q, "source_dataset", None) or "dataset"
    return _badge(
        f"{CC_BY} · {dataset}", getattr(q, "license_url", None) or "/licenses"
    )


# --------------------------------------------------------------------------- questions
def badge_for_question(q, school_name: str | None = None) -> dict:
    """The badge a stored question wears, in priority order.

    Quarantine outranks everything (it is a visibility rule, not a provenance note),
    then the import marker, then authorship, then the external sources.
    """
    if getattr(q, "status", None) == "quarantined" or getattr(q, "tier", None) == "B":
        return _badge(QUARANTINED, getattr(q, "source_url", None) or "/licenses")

    source_type = (getattr(q, "source_type", "") or "").lower()
    if source_type in {"imported", "teacher_imported"}:
        return _badge(
            f"{TEACHER_IMPORTED} · {school_name or 'this school'}",
            None,
        )

    if source_type in {"ai", "ai_generated"}:
        return _badge(AI_GENERATED, None)

    board = getattr(q, "board", None)
    if board:
        year = getattr(q, "year", None)
        session = getattr(q, "session", None) or ""
        head = MODEL_PAPER if source_type == "model_paper" else BOARD_PAST_PAPER
        parts = [head, board, str(year) if year else None]
        if session:
            parts.append(session)
        label = " · ".join(p for p in parts if p)
        badge = _badge(label, getattr(q, "source_url", None))
        # the same item can also travel under a dataset licence: keep both obligations
        cc = _cc_by_badge(q)
        if cc:
            badge["secondary"] = [cc]
        return badge

    cc = _cc_by_badge(q)
    if cc:
        return cc

    return _badge(AUTHORED, None)


def badge_for_slo(slo) -> dict:
    """An SLO wears the same vocabulary — a board-issued list would say so."""
    if getattr(slo, "source_type", "") == "authored":
        return _badge(AUTHORED, None)
    board = getattr(slo, "board", None)
    if board:
        return _badge(f"{BOARD_PAST_PAPER} · {board}", getattr(slo, "source_url", None))
    return _badge(CC_BY if (getattr(slo, "license", "") or "").upper().startswith("CC-BY")
                  else AUTHORED, getattr(slo, "source_url", None) or getattr(slo, "license_url", None))


def badge_for_pattern(pattern) -> dict:
    """Board schemes wear the same vocabulary: a superseded scheme says so."""
    status = (getattr(pattern, "scheme_status", "") or "").lower()
    if status == "superseded":
        return _badge(SUPERSEDED, getattr(pattern, "document_url", None))
    if status == "house":
        return _badge(AUTHORED, getattr(pattern, "document_url", None))
    return _badge(
        f"{BOARD_PAST_PAPER} · {getattr(pattern, 'board', '')}"
        + (f" · {pattern.document_year}" if getattr(pattern, "document_year", None) else ""),
        getattr(pattern, "document_url", None),
    )
