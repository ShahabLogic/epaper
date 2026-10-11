"""OCR the image-only PDFs in the past-paper library, one JSON per PDF (resumable).

Per page:
  * if PyMuPDF finds a text layer (>= 40 chars): text_source='text_layer', text kept as-is.
  * else: render 200 dpi, run tesseract (urd+eng, psm 6, TSV) and keep the words.
    mean word confidence < 60 (or no words)  -> status 'text_unavailable', text None.
    otherwise                                 -> status 'ok', text kept.

Why tesseract directly and not ocrmypdf: ocrmypdf's --sidecar output has no word confidence,
and the confidence is what separates usable from unusable OCR here (see
docs/evidence/ocr/calibration.md). ocrmypdf was installed and run on a sample (docs/evidence/ocr).

Output: data/ocr/pages/<sha8>.json  {sha256, local_path, pages:[{page_no, status, text, conf, source}]}
"""
from __future__ import annotations

import csv
import io
import json
import os
import statistics
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path("/home/user")
OUT = ROOT / "data/ocr/pages"
TMP = ROOT / "data/ocr/tmp"
CONF_THRESHOLD = 60.0
MIN_TEXT_LAYER_CHARS = 40
DPI = 200


def ocr_page(png: Path) -> tuple[float | None, str]:
    env = {"OMP_THREAD_LIMIT": "1", "PATH": os.environ.get("PATH", "/usr/bin:/bin")}
    out = subprocess.run(["tesseract", str(png), "-", "-l", "urd+eng", "--psm", "6", "tsv"],
                         capture_output=True, text=True, env=env).stdout
    words = [r for r in csv.DictReader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE)
             if (r.get("text") or "").strip() and float(r.get("conf") or -1) >= 0]
    if not words:
        return None, ""
    conf = statistics.mean(float(w["conf"]) for w in words)
    lines: dict[tuple, list[str]] = {}
    for w in words:
        lines.setdefault((w["block_num"], w["par_num"], w["line_num"]), []).append(w["text"])
    text = "\n".join(" ".join(ws) for ws in lines.values())
    return round(conf, 1), text


def process(job: tuple[str, str, str]) -> str:
    sha, rel, local = job
    dest = OUT / f"{sha[:8]}.json"
    if dest.exists():
        return f"skip {sha[:8]}"
    import pymupdf  # imported in the worker
    TMP.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(ROOT / "data" / local))
    pages = []
    for i, page in enumerate(doc, start=1):
        layer = page.get_text().strip()
        if len(layer) >= MIN_TEXT_LAYER_CHARS:
            pages.append({"page_no": i, "status": "ok", "text": layer, "conf": None, "source": "text_layer"})
            continue
        png = TMP / f"{sha[:8]}_{i}.png"
        page.get_pixmap(dpi=DPI).save(str(png))
        conf, text = ocr_page(png)
        png.unlink(missing_ok=True)
        if conf is None or conf < CONF_THRESHOLD:
            pages.append({"page_no": i, "status": "text_unavailable", "text": None, "conf": conf, "source": "ocr"})
        else:
            pages.append({"page_no": i, "status": "ok", "text": text, "conf": conf, "source": "ocr"})
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps({"sha256": sha, "local_path": local, "pages": pages}, ensure_ascii=False),
                   encoding="utf-8")
    tmp.rename(dest)  # atomic: a half-written file is never seen as done
    return f"done {sha[:8]} pages={len(pages)}"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    idx = json.loads((ROOT / "data/raw/past_papers_index.json").read_text(encoding="utf-8"))
    jobs = [(x["sha256"], x["local_path"], x["local_path"]) for x in idx if not x.get("excluded")]
    jobs = [(sha, rel, rel) for sha, rel, _ in jobs]
    workers = int(os.environ.get("OCR_WORKERS", "2"))
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for msg in ex.map(process, jobs):
            print(msg, flush=True)
    print("ALL DONE", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
