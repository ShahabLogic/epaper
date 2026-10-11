"""Marks from the pattern, and the approval gate that enforces them (R-66).

The marks a question carries must agree with the GOVERNING pattern for its class and subject.
That is the pattern whose `scheme_status` is `current` (`seed_data/patterns.json`), preferring
the one the product owner marked `is_default`. `superseded` and `house` patterns are never used
to set or check marks, because they do not govern a current exam.

A question whose marks disagree is flagged `marks_check = 'mismatch'`. It cannot be approved
until an override reason is given, and then it is stored in `marks_override_reason` and marked
`overridden`. Nothing is deleted, and the approval path cannot skip the check.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import HTTPException

PATTERNS_PATH = Path(__file__).resolve().parent.parent / "seed_data" / "patterns.json"

MISMATCH = "mismatch"
OVERRIDDEN = "overridden"
NO_PATTERN = "no_pattern"


@lru_cache(maxsize=1)
def _patterns() -> tuple[dict[str, Any], ...]:
    data = json.loads(PATTERNS_PATH.read_text(encoding="utf-8"))
    return tuple(data["patterns"])


def governing_pattern(class_level: int, subject: str) -> dict[str, Any] | None:
    """The current pattern for this class and subject, or None when no pattern covers it."""
    matches = [
        p for p in _patterns()
        if p.get("class_level") == class_level
        and str(p.get("subject", "")).strip().lower() == subject.strip().lower()
        and p.get("scheme_status") == "current"
    ]
    if not matches:
        return None
    for p in matches:
        if p.get("is_default"):
            return p
    return matches[0]


def expected_marks(class_level: int, subject: str, item_type: str) -> int | None:
    """marks_per_item for this item type under the governing pattern, read from the JSON."""
    pattern = governing_pattern(class_level, subject)
    if pattern is None:
        return None
    for section in pattern.get("sections", []):
        if section.get("item_type") == item_type:
            return int(section["marks_per_item"])
    return None


def refresh(q: Any) -> str | None:
    """Recompute `q.marks_check` from the current marks. Returns the new value."""
    expected = expected_marks(q.class_level, q.subject, q.item_type)
    if expected is None or q.marks == expected:
        q.marks_check = None
    else:
        q.marks_check = OVERRIDDEN if q.marks_override_reason else MISMATCH
    return q.marks_check


def is_blocked(q: Any) -> bool:
    """True when this draft may not be approved until someone overrides its marks."""
    return refresh(q) == MISMATCH


def mismatch_detail(q: Any) -> str:
    expected = expected_marks(q.class_level, q.subject, q.item_type)
    pattern = governing_pattern(q.class_level, q.subject)
    code = pattern["code"] if pattern else "none"
    return (
        f"marks mismatch — review before approval: {q.code} has {q.marks} mark(s) for a "
        f"{q.item_type} item, but pattern {code} sets {expected}. Approve with an override "
        f"reason to proceed."
    )


def block_and_persist(db: Any, q: Any, override_reason: str | None = None) -> None:
    """assert_approvable, but a refused approval still saves the `mismatch` flag, so the review queue
    shows why. The exception is re-raised, so the caller never approves."""
    try:
        assert_approvable(q, override_reason)
    except HTTPException:
        db.commit()
        raise


def assert_approvable(q: Any, override_reason: str | None = None) -> None:
    """Raise 409 when approval is blocked. With a reason, store it and let the approval through."""
    if not is_blocked(q):
        return
    reason = (override_reason or "").strip()
    if not reason:
        raise HTTPException(409, mismatch_detail(q))
    q.marks_override_reason = reason
    q.marks_check = OVERRIDDEN
