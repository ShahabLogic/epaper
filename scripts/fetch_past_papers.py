"""Fetch public board past/model papers from the owner-cleared sources only.

Cleared (see DATA_SOURCES.md §12-13):
  * web.bisemultan.edu.pk (+ bisemultan.edu.pk redirect host): past and model papers, PDFs on-domain.
  * biek.edu.pk: ModelPaper/ PDFs (model papers). robots disallow list respected.
  * drive.google.com: NARROW. Only file links found on bisemultan.edu.pk pages. No folder crawling,
    no search, no auth. Direct-download URL pattern only. Failure >20% stops the run.
Not fetched: fbise.edu.pk (403), biseattock (unreachable), biselahore (no past papers on-domain),
PCTB, commercial sites.

Rules: robots.txt is checked for every URL before fetching; 2 s minimum gap per host;
Wayback (web.archive.org) is tried once for each 404 on a cleared board domain.
Output: data/raw/past_papers/<sha8>.pdf plus data/raw/past_papers_manifest.jsonl (one row per
fetched file, and one row per skipped link with its reason).
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.robotparser
from pathlib import Path

import requests

UA = "PaperDeskResearchBot/1.0 (research; contact: owner)"
ROOT = Path("/home/user/data/raw")
OUT = ROOT / "past_papers"
MANIFEST = ROOT / "past_papers_manifest.jsonl"
MIN_GAP = 2.0
_last: dict[str, float] = {}
_robots: dict[str, urllib.robotparser.RobotFileParser] = {}
sess = requests.Session()
sess.headers["User-Agent"] = UA
MAX_PAGES = 45

BM = "web.bisemultan.edu.pk"
SEED_PAGES = [
    f"https://{BM}/past-question-papers/",
    f"https://{BM}/past-papers-9th/",
    f"https://{BM}/past-papers-10th/",
    f"https://{BM}/past-papers-part-i/",
    f"https://{BM}/past-papers-part-ii/",
    f"https://{BM}/model-papers-matric/",
    f"https://{BM}/model-papers-inter/",
    f"https://{BM}/question-papers-matric-1st-annual-2025-10th-examination/",
]
BIEK_SEEDS = ["https://biek.edu.pk/modelpaper.asp"]
PAGE_RE = re.compile(
    r"(question-papers|past-papers|model-papers|papers-and-answer|questions-papers|"
    r"practicals-questions|inter-part-i|-annual-|-supply-)", re.I)
SKIP_RE = re.compile(r"(datesheet|position|admission|notification|press|result|migration|"
                     r"gazette|tender|scholarship|fee|contact|category/(?!past_papers))", re.I)
SUBJECTS = ["Biology", "Chemistry", "Physics", "Mathematics", "General Maths", "General Science",
            "Computer Science", "English", "Urdu", "Islamiat", "Pakistan Studies", "Civics", "Economics",
            "Education", "Ethics", "Geography", "History of Islam", "History of Pakistan", "Arbi",
            "Health and Physical Education", "Food and Nutrition", "Clothing and Textile",
            "Electrical Wiring", "Geometrical and Technical Drawings", "Elements of Home Economics",
            "Tarjuma Tul Quran", "Islamiat Compulsory", "Psychology", "Sociology", "Statistics",
            "Commerce", "Accounting", "Philosophy", "Logic", "Sindhi", "Pashto", "Punjabi"]


def _host(url: str) -> str:
    return urllib.parse.urlsplit(url).netloc.lower()


def robots_ok(url: str) -> bool:
    host = _host(url)
    if host == "drive.google.com":
        return True  # narrow clearance; see module doc (no robots file used for drive)
    if host not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        base = f"https://{host}/robots.txt"
        try:
            r = sess.get(base, timeout=30)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except requests.RequestException:
            rp.parse(["User-agent: *", "Disallow: /"])  # unreadable robots -> do not fetch
        _robots[host] = rp
    return _robots[host].can_fetch(UA, url) or _robots[host].can_fetch("*", url)


def polite_get(url: str, **kw) -> requests.Response | None:
    host = _host(url)
    gap = MIN_GAP - (time.time() - _last.get(host, 0.0))
    if gap > 0:
        time.sleep(gap)
    _last[host] = time.time()
    try:
        return sess.get(url, timeout=60, allow_redirects=True, **kw)
    except requests.RequestException as exc:
        print("  request error", url, exc, file=sys.stderr)
        return None


def classify(url: str, text: str, page: str) -> dict:
    blob = f"{url} {text} {page}".lower()
    cls = None
    for pat, c in ((r"\b(9th|class[ -]?9|nine)\b", 9), (r"\b(10th|class[ -]?10|matric[ -]?(2|II))\b", 10),
                   (r"(11th|inter[ -]?(part[ -]?)?i\b|inter-part-i|hssc[ -]?1st|inter[ -]?1st)", 11),
                   (r"(12th|inter[ -]?(part[ -]?)?ii\b|inter-part-ii|hssc[ -]?2nd|inter[ -]?2nd)", 12)):
        if re.search(pat, blob):
            cls = c
            break
    if cls is None and "10th" in page.lower():
        cls = 10
    yr = re.search(r"(19|20)\d{2}", f"{url} {text} {page}")
    session = "Supply" if "supply" in blob else ("Annual" if "annual" in blob else None)
    subject = next((s for s in sorted(SUBJECTS, key=len, reverse=True)
                    if s.lower() in text.lower()), None)
    kind = "answer_key" if re.search(r"answer|key", f"{url} {text}", re.I) and not re.search(r"question", text, re.I) else "paper"
    return {"class": cls, "year": int(yr.group(0)) if yr else None, "session": session,
            "subject": subject, "doc_type": kind}


def is_model(url: str, page: str) -> bool:
    return "model" in f"{url} {page}".lower() or "/modelpaper" in url.lower()


def write_manifest(rows: list[dict]) -> None:
    with MANIFEST.open("a", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def save_pdf(content: bytes, meta: dict, rows: list[dict]) -> None:
    sha = hashlib.sha256(content).hexdigest()
    path = OUT / f"{sha[:8]}.pdf"
    if not path.exists():
        path.write_bytes(content)
    meta.update({"sha256": sha, "bytes": len(content), "local_path": str(path.relative_to(ROOT.parent)),
                 "status": "fetched", "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    rows.append(meta)


def fetch_document(url: str, meta: dict, rows: list[dict], drive_stats: dict | None = None) -> bool:
    """Fetch one PDF. Returns False when it is skipped (recorded in rows)."""
    if not robots_ok(url):
        rows.append({**meta, "url": url, "status": "skipped", "reason": "robots_disallow"})
        return False
    r = polite_get(url)
    if r is not None and r.status_code == 404 and _host(url) in (BM, "bisemultan.edu.pk", "biek.edu.pk"):
        wb = f"https://web.archive.org/web/2025/{url}"
        r = polite_get(wb)
        meta = {**meta, "wayback": True}
        url = wb
    if drive_stats is not None and "drive.google.com" in _host(url):
        drive_stats["attempted"] += 1
    ok = r is not None and r.status_code == 200 and r.content[:4] == b"%PDF"
    if not ok and r is not None and "drive.google.com" in _host(url) and "text/html" in r.headers.get("content-type", ""):
        m_conf = re.search(r'name="confirm" value="([^"]+)"', r.text)
        m_uuid = re.search(r'name="uuid" value="([^"]+)"', r.text)
        if m_conf:
            params = {"confirm": m_conf.group(1)}
            if m_uuid:
                params["uuid"] = m_uuid.group(1)
            r = polite_get(url.split("&confirm=")[0], params=params)
            ok = r is not None and r.status_code == 200 and r.content[:4] == b"%PDF"
    if ok:
        save_pdf(r.content, meta, rows)
        return True
    reason = f"http_{r.status_code}" if r is not None else "no_response"
    if r is not None and r.status_code == 200 and r.content[:4] != b"%PDF":
        reason = "not_pdf"
    rows.append({**meta, "url": url, "status": "skipped", "reason": reason})
    if drive_stats is not None and "drive.google.com" in _host(url):
        drive_stats["failed"] += 1
    return False


def links(page_url: str, body: str) -> list[tuple[str, str]]:
    out = []
    for m in re.finditer(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', body, re.S | re.I):
        href = html.unescape(m.group(1))
        text = re.sub(r"<[^>]+>", " ", m.group(2))
        text = html.unescape(re.sub(r"\s+", " ", text)).strip()
        out.append((urllib.parse.urljoin(page_url, href), text))
    return out


def refetch_from_manifest() -> int:
    """Re-create the PDFs recorded as fetched in the manifest, verifying each sha256.

    Used after the workspace snapshot drops the large PDF folder. Nothing is discovered and
    nothing that failed before is retried: only rows with status 'fetched' are requested.
    """
    OUT.mkdir(parents=True, exist_ok=True)
    rows = [json.loads(l) for l in MANIFEST.read_text(encoding="utf-8").splitlines() if l.strip()]
    wanted = {r["sha256"]: r for r in rows if r.get("status") == "fetched"}
    ok = bad = 0
    for sha, meta in wanted.items():
        path = ROOT.parent / meta["local_path"]
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == sha:
            ok += 1
            continue
        if meta.get("via") == "drive_narrow":
            fid = re.search(r"/file/d/([^/]+)", meta["source_url"]).group(1)
            url = f"https://drive.google.com/uc?export=download&id={fid}"
        else:
            url = meta["source_url"]
        if not robots_ok(url):
            bad += 1
            print("robots now disallows", url, file=sys.stderr)
            continue
        r = polite_get(url)
        if r is None or r.status_code != 200 or r.content[:4] != b"%PDF":
            bad += 1
            print("refetch failed", url, getattr(r, "status_code", None), file=sys.stderr)
            continue
        if hashlib.sha256(r.content).hexdigest() != sha:
            bad += 1
            print("sha mismatch (content changed)", url, file=sys.stderr)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(r.content)
        ok += 1
    print(json.dumps({"verified_or_refetched": ok, "failed": bad, "total": len(wanted)}))
    return 0 if bad == 0 else 4


def main() -> int:
    if "--from-manifest" in sys.argv:
        return refetch_from_manifest()
    OUT.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    drive_stats = {"attempted": 0, "failed": 0}
    seen_pdf: set[str] = set()
    # 1. Seed pages (skipped with --biek-only) -> discover per-exam pages (one level) and direct PDFs/Drive links.
    pages: list[tuple[str, str]] = [(u, u) for u in SEED_PAGES]
    crawled: set[str] = set()
    discovered_pages: list[str] = []
    i = 0
    biek_only = "--biek-only" in sys.argv
    if biek_only:
        pages = []  # BIEK pass only: no BISE Multan crawl, no Drive fetches
    while i < len(pages) and len(crawled) < MAX_PAGES:
        page_url, _ = pages[i]
        i += 1
        if page_url in crawled or not robots_ok(page_url):
            continue
        crawled.add(page_url)
        r = polite_get(page_url)
        if r is None or r.status_code != 200:
            rows.append({"page": page_url, "status": "skipped", "reason": f"page_{getattr(r, 'status_code', 'none')}"})
            continue
        for href, text in links(page_url, r.text):
            host = _host(href)
            path = urllib.parse.urlsplit(href).path.lower()
            if host in (BM, "bisemultan.edu.pk") and path.endswith(".pdf") and href not in seen_pdf:
                seen_pdf.add(href)
                kind = "model_paper" if is_model(href, page_url) else "past_paper"
                meta = {"board": "BISE Multan", "source_page": page_url, "anchor": text,
                        "source_url": href, "source_type_hint": kind, **classify(href, text, page_url)}
                if kind == "model_paper":
                    meta["doc_type"] = "model_paper" if meta["doc_type"] == "paper" else meta["doc_type"]
                fetch_document(href, meta, rows)
            elif host == "drive.google.com" and page_url.startswith(f"https://{BM}") and "/file/d/" in href:
                fid = re.search(r"/file/d/([^/]+)", href).group(1)
                if fid in seen_pdf:
                    continue
                seen_pdf.add(fid)
                dl = f"https://drive.google.com/uc?export=download&id={fid}"
                meta = {"board": "BISE Multan", "source_page": page_url, "anchor": text,
                        "source_url": href, "via": "drive_narrow",
                        "source_type_hint": "past_paper", **classify(href, text, page_url)}
                fetch_document(dl, meta, rows, drive_stats)
                if drive_stats["attempted"] >= 5 and drive_stats["failed"] / drive_stats["attempted"] > 0.2:
                    print("STOP: Drive failures above 20%", drive_stats, file=sys.stderr)
                    write_manifest(rows)
                    return 3
            elif host in (BM, "bisemultan.edu.pk") and PAGE_RE.search(path) and not SKIP_RE.search(path):
                if page_url in SEED_PAGES and href not in discovered_pages:
                    discovered_pages.append(href)
                    pages.append((href, page_url))
    # 2. BIEK model papers (ModelPaper/ PDFs). Scheme and form documents are not fetched.
    for seed in BIEK_SEEDS:  # runs after the BISE pass (or alone with --biek-only)
        if not robots_ok(seed):
            continue
        r = polite_get(seed)
        if r is None or r.status_code != 200:
            rows.append({"page": seed, "status": "skipped", "reason": "page_error"})
            continue
        for href, text in links(seed, r.text):
            if _host(href) == "biek.edu.pk" and "modelpaper" in href.lower() and href.lower().endswith(".pdf") and href not in seen_pdf:
                seen_pdf.add(href)
                meta = {"board": "BIEK", "source_page": seed, "anchor": text, "source_url": href,
                        "source_type_hint": "model_paper", **classify(href, text, seed)}
                meta["doc_type"] = "model_paper"
                fetch_document(href, meta, rows)
    write_manifest(rows)
    fetched = [r for r in rows if r.get("status") == "fetched"]
    skipped = [r for r in rows if r.get("status") == "skipped"]
    print(json.dumps({"crawled_pages": len(crawled), "fetched": len(fetched), "skipped": len(skipped),
                      "drive": drive_stats}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
