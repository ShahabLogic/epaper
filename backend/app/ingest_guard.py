"""One list of upstream sources that must never be imported as someone else's content.

Owner decision (R-59, 2026-10-10): rows whose upstream source is a commercial site on the
exclusion list are skipped by every import path, and the skip is logged with a reason.
The list lives here, once. Matching ignores case, spaces and punctuation, so
"Ustad 360", "USTAD 360" and "ustad360" are the same source.

To add a source, add its display name to `EXCLUDED_UPSTREAM_SOURCES`. Do not add a
second list anywhere else.
"""
from __future__ import annotations

import re

EXCLUDED_UPSTREAM_SOURCES: tuple[str, ...] = (
    "Ustad 360",
)

_KEY = re.compile(r"[^a-z0-9]")


def normalise(name: str | None) -> str:
    """'Ustad 360' -> 'ustad360'. Empty or None -> ''."""
    return _KEY.sub("", (name or "").lower())


_EXCLUDED_KEYS = frozenset(normalise(n) for n in EXCLUDED_UPSTREAM_SOURCES)


def is_excluded(name: str | None) -> bool:
    key = normalise(name)
    return bool(key) and key in _EXCLUDED_KEYS


def excluded_names_in(row: dict) -> list[str]:
    """Every excluded source named by an upstream row (its `source` list)."""
    return [s.get("name", "") for s in (row.get("source") or []) if is_excluded(s.get("name"))]


def canonical_name(name: str) -> str:
    """The display name for an excluded source, e.g. 'USTAD 360' -> 'Ustad 360'."""
    key = normalise(name)
    for n in EXCLUDED_UPSTREAM_SOURCES:
        if normalise(n) == key:
            return n
    return name


def provenance_note(upstream: str) -> str:
    return f"Upstream: {canonical_name(upstream)} (commercial, excluded from public counting)."
