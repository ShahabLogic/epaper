"""Install the system libraries Chromium needs — without root.

Why this exists
---------------
Playwright's browser download does not include glibc-level dependencies, `apt-get`
needs root, and installed packages do not survive a sandbox restore. So: resolve the
exact .deb filenames from the Ubuntu **noble** package index (glibc 2.39, safe for the
glibc 2.41 runtime in this image — the current `pool/` listing ships builds that want
glibc 2.43), download them, and unpack them under ~/.local/chromium-libs.

`scripts/evidence_slice4.py` calls `library_path()` so the browser finds them.

Usage:
    python3 scripts/fetch_chromium_libs.py
"""
from __future__ import annotations

import gzip
import pathlib
import re
import subprocess
import sys
import urllib.request

UBUNTU = "http://archive.ubuntu.com/ubuntu/"
INDEX_URL = UBUNTU + "dists/noble/main/binary-amd64/Packages.gz"
OUT = pathlib.Path.home() / ".local" / "chromium-libs"
DEBS = pathlib.Path("/tmp/playwright-debs")

# Chromium's direct dependencies that this image does not already provide.
PACKAGES = [
    "libnspr4", "libnss3", "libxdamage1", "libxres1", "libxkbcommon0",
    "libasound2t64", "libavahi-client3", "libavahi-common3",
    "libxfixes3", "libxrandr2", "libxext6", "libxi6", "libxtst6",
    "libxau6", "libxdmcp6", "libxcb1", "libx11-6", "libx11-xcb1",
    # these live in universe on noble; fetched separately if the main index lacks them
    "libatk1.0-0", "libatk-bridge2.0-0", "libatspi2.0-0", "libcups2",
]
# Ubuntu 24.04 ("noble") renamed a batch of libraries with a `t64` suffix during the
# 64-bit time_t transition, so `libatk1.0-0` no longer exists there — it is
# `libatk1.0-0t64`. Try the plain name first, then the t64 name, so this keeps working
# whichever side of that rename the index is on.
UNIVERSE = [
    "libatk1.0-0", "libatk-bridge2.0-0", "libatspi2.0-0", "libcups2",
]
T64_FALLBACKS = {
    "libatk1.0-0": "libatk1.0-0t64",
    "libatk-bridge2.0-0": "libatk-bridge2.0-0t64",
    "libatspi2.0-0": "libatspi2.0-0t64",
    "libcups2": "libcups2t64",
}
UNIVERSE_INDEX = UBUNTU + "dists/noble/universe/binary-amd64/Packages.gz"


def _index(url: str) -> dict[str, str]:
    """package name -> pool filename, from a Packages.gz index."""
    data = gzip.decompress(urllib.request.urlopen(url, timeout=90).read()).decode(
        "utf-8", "replace"
    )
    out: dict[str, str] = {}
    for block in data.split("\n\n"):
        name = re.search(r"^Package: (.+)$", block, re.M)
        filename = re.search(r"^Filename: (.+)$", block, re.M)
        if name and filename and name.group(1) not in out:
            out[name.group(1)] = filename.group(1)
    return out


def _unpack(filename: str, cache: pathlib.Path) -> bool:
    url = UBUNTU + filename
    target = cache / pathlib.Path(filename).name
    if not target.exists():
        try:
            urllib.request.urlretrieve(url, target)
        except Exception as exc:  # noqa: BLE001
            print(f"    download failed: {type(exc).__name__}")
            return False
    result = subprocess.run(
        ["dpkg-deb", "-x", str(target), str(OUT)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    )
    return result.returncode == 0


def library_path() -> str:
    """The LD_LIBRARY_PATH the browser needs. Returns '' if nothing was fetched."""
    libdirs = sorted({str(p.parent) for p in OUT.rglob("lib*.so*")}) if OUT.exists() else []
    return ":".join(libdirs)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    DEBS.mkdir(parents=True, exist_ok=True)

    print("reading the noble package index…")
    main_index = _index(INDEX_URL)
    universe_index = _index(UNIVERSE_INDEX)
    index = {**main_index, **universe_index}

    installed = 0
    for pkg in PACKAGES:
        filename = index.get(pkg)
        if not filename and pkg in T64_FALLBACKS:
            alt = T64_FALLBACKS[pkg]
            filename = index.get(alt)
            if filename:
                print(f"  {pkg}: found as {alt} (noble time_t rename)")
        if not filename:
            print(f"  {pkg}: not in the noble index (skipped)")
            continue
        print(f"  {pkg}: {pathlib.Path(filename).name}")
        if _unpack(filename, DEBS):
            installed += 1

    print(f"\n{installed} packages unpacked into {OUT}")
    print(f"LD_LIBRARY_PATH={library_path()}")
    return 0 if installed else 1


if __name__ == "__main__":
    sys.exit(main())
