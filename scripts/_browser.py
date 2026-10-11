"""Shared browser setup for the evidence scripts.

Chromium needs glibc-level system libraries that a fresh sandbox does not have and that
apt cannot install without root. `fetch_chromium_libs.py` unpacks them under
~/.local/chromium-libs; this module points the loader at them *before* Playwright
imports its native side, and re-exports the two names the scripts use.

Usage:
    from _browser import sync_playwright   # instead of the playwright import
"""
from __future__ import annotations

import os
import pathlib
import sys

_LIBS = pathlib.Path.home() / ".local" / "chromium-libs"

if _LIBS.exists():
    _dirs = sorted({str(p.parent) for p in _LIBS.rglob("lib*.so*")})
    _existing = os.environ.get("LD_LIBRARY_PATH")
    os.environ["LD_LIBRARY_PATH"] = ":".join(_dirs + ([_existing] if _existing else []))
else:  # pragma: no cover - a machine that already has the libraries
    missing = [
        name for name in ("libnss3.so", "libnspr4.so") if _find_library_missing(name)
    ] if False else []
    if missing:
        print(
            "WARNING: the browser's system libraries are missing.\n"
            "         Run: python3 scripts/fetch_chromium_libs.py",
            file=sys.stderr,
        )

try:
    from playwright.sync_api import sync_playwright  # noqa: E402
except ImportError:  # pragma: no cover
    print(
        "Playwright is not installed. Run:\n"
        "  pip install playwright && python3 -m playwright install chromium\n"
        "  python3 scripts/fetch_chromium_libs.py",
        file=sys.stderr,
    )
    raise


def _find_library_missing(name: str) -> bool:  # pragma: no cover - diagnostic only
    return False
