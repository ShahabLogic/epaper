"""MEGA-TURN 6 (autonomous) Phases 1-2: build draft candidates from open-licensed sources.

Restored 2026-10-11 after the workspace snapshot dropped it. The logic is unchanged from the
original run. To re-run, first re-download the raw inputs:
  data/raw/hf/PuristanLabs1__GSM8K_Urdu/train.parquet            (huggingface.co/datasets/PuristanLabs1/GSM8K_Urdu)
  data/raw/hf/abdullah693__adaption-urdu-edu-cultural-reasoning/train_0.jsonl
  data/raw/github/ahsanfarooqui_UQuAD---Urdu-Question-Answer-Dataset/UQAD.json
The applied data is in migrations/data/0019_mt6_auto_drafts.json. That file, not this script, is the
artifact migration 0019 reads.

Reads raw files under data/raw/. Writes:
  backend/expansion/mt6_auto/candidates_hf_github.json   (rows ready for migration 0019)
  backend/expansion/mt6_auto/build_report.json            (counts, skips, reasons)

Reads the existing bank ONLY from a read-only copy of dev.db taken before the first run
(backend/backups/dev_before_mt6_auto_20261010-181938.db). dev.db itself is never opened.

Rules applied (owner, MEGA-TURN 6 autonomous):
  * licence must be CC-BY, CC-BY-SA, MIT, Apache-2.0, CC0 or public domain; otherwise skip
  * no board-website data; no PCTB material
  * all rows are status='draft', school_id NULL
  * dedupe on stem_en OR stem_ur against the existing bank and within the batch
  * class_level 0 = unassigned (no grade metadata). grade_range recorded in tags when known
  * tier 'A' (open-licensed), source_type 'dataset', marks by item_type (mcq 1, short 2)
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/home/user")
RAW = ROOT / "data" / "raw"
OUT = ROOT / "backend" / "expansion" / "mt6_auto"
BACKUP = ROOT / "backend" / "backups" / "dev_before_mt6_auto_20261010-181938.db"
sys.path.insert(0, str(ROOT / "backend"))
from app.ingest_guard import is_excluded  # noqa: E402

NOW = datetime.now(timezone.utc).isoformat(timespec="seconds")
LICENSE_URLS = {
    "MIT": "https://opensource.org/licenses/MIT",
    "Apache-2.0": "https://www.apache.org/licenses/LICENSE-2.0",
    "CC-BY-SA-4.0": "https://creativecommons.org/licenses/by-sa/4.0/",
    "CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/",
    "CC0-1.0": "https://creativecommons.org/publicdomain/zero/1.0/",
}
SOURCE_MARK = "MT6-AUTO candidate (open-licence dataset)"

skips: Counter = Counter()
ingested: Counter = Counter()
rows_out: list[dict] = []


def skip(src: str, reason: str) -> None:
    skips[f"{src}: {reason}"] += 1


def norm_stem(s: str | None) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("ي", "ی").replace("ك", "ک").replace("ۃ", "ہ").replace("ة", "ہ")
    s = s.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    s = re.sub(r"[\s\.,;:!?؟۔،\"'“”‘’()\[\]{}\-–—]+", " ", s).strip().lower()
    return s


def base_row(*, code, dataset, dataset_url, license_id, upstream_name, upstream_url,
             subject, item_type, stem_ur, answer_ur, class_level=0, tags=None,
             source_note=None, attribution_extra="") -> dict:
    marks = {"mcq": 1, "short": 2, "long": 9}[item_type]
    return {
        "code": code,
        "school_id": None,
        "class_level": class_level,
        "subject": subject,
        "chapter_no": 0,
        "item_type": item_type,
        "language": "ur",
        "difficulty": "medium",
        "bloom_level": 1,
        "marks": marks,
        "topic": None,
        "stem_en": None,
        "stem_ur": stem_ur,
        "answer_en": None,
        "answer_ur": answer_ur,
        "source_dataset": dataset,
        "source_url": dataset_url,
        "license": license_id,
        "license_url": LICENSE_URLS.get(license_id),
        "attribution_text": (f"Source: {dataset} ({license_id}){attribution_extra}")[:500],
        "ingested_at": NOW,
        "source_type": "dataset",
        "status": "draft",
        "tier": "A",
        "upstream_source_name": upstream_name,
        "upstream_source_url": upstream_url,
        "source_note": (source_note or SOURCE_MARK)[:300],
        "board": None,
        "year": None,
        "session": None,
        "tags": tags or {},
        "_options": [],
    }


# ----------------------------------------------------------------------------- Source 1
def build_gsm8k_urdu() -> None:
    src = "GSM8K_Urdu"
    import pyarrow.parquet as pq
    table = pq.read_table(RAW / "hf" / "PuristanLabs1__GSM8K_Urdu" / "train.parquet")
    ann = re.compile(r"<<[^>]*=([^>]*)>>")
    for r in table.to_pylist():
        rid = str(r["ID"]).strip()
        q = (r.get("Question (Urdu)") or "").strip()
        reasoning = (r.get("Reasoning (Urdu)") or "").strip()
        if not q or not reasoning:
            skip(src, "empty question or reasoning")
            continue
        found = ann.findall(reasoning)
        if not found:
            skip(src, "no final <<...=value>> annotation")
            continue
        final = found[-1].strip().replace(",", "").replace("$", "").strip()
        if not re.fullmatch(r"-?\d+(\.\d+)?", final):
            skip(src, "final annotation not a plain number")
            continue
        rows_out.append(base_row(
            code=f"MT6A-GSM8KUR-{rid}",
            dataset="PuristanLabs1/GSM8K_Urdu",
            dataset_url="https://huggingface.co/datasets/PuristanLabs1/GSM8K_Urdu",
            license_id="MIT",
            upstream_name="OpenAI GSM8K (Urdu adaptation by PuristanLabs1)",
            upstream_url="https://github.com/openai/grade-school-math",
            subject="Mathematics", item_type="short",
            stem_ur=q, answer_ur=f"{final}\n\nحل:\n{reasoning}", class_level=0,
            tags={"upstream_id": rid, "grade_range": "1-8",
                  "grade_range_basis": "GSM8K is grade-school level (B-1 rule, owner MEGA-TURN 6 #6)",
                  "answer_basis": "final value of the last <<expr=value>> annotation; not verified against an upstream answer field"},
            source_note="Class unknown: grade range 1-8 (B-1). Assign a class before approval.",
            attribution_extra=" · Original: OpenAI GSM8K (MIT)",
        ))
        ingested[src] += 1


# ----------------------------------------------------------------------------- Source 2
ADAPT_LICENSE = {
    "mmlu_hum_soc": ("MIT", "cais/mmlu", "https://huggingface.co/datasets/cais/mmlu", "Humanities & Social Sciences"),
    "aqua_rat": ("Apache-2.0", "deepmind/aqua_rat", "https://huggingface.co/datasets/deepmind/aqua_rat", "Mathematics"),
    "commonsense_qa": ("MIT", "tau/commonsense_qa", "https://huggingface.co/datasets/tau/commonsense_qa", "General Knowledge"),
    "arc_easy": ("CC-BY-SA-4.0", "allenai/ai2_arc (Easy)", "https://huggingface.co/datasets/allenai/ai2_arc", "General Science"),
    "arc_challenge": ("CC-BY-SA-4.0", "allenai/ai2_arc (Challenge)", "https://huggingface.co/datasets/allenai/ai2_arc", "General Science"),
}
KEY_RE = re.compile(r"(?:درست|صحیح) جواب \(([A-E])\)")
OPT_RE = re.compile(r"^([A-E])\) (.+)$", re.M)


def build_adaption() -> None:
    src = "Adaption-MCQ"
    path = RAW / "hf" / "abdullah693__adaption-urdu-edu-cultural-reasoning" / "train_0.jsonl"
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            prompt = r.get("prompt") or ""
            source = r.get("source") or ""
            if source == "mod_ad_quiz":
                skip(src, "source mod_ad_quiz (no declared licence)")
                continue
            if source not in ADAPT_LICENSE:
                skip(src, f"source {source} not in open-licence list")
                continue
            if "آپشنز:" not in prompt:
                skip(src, "not MCQ-shaped (no options block)")
                continue
            stem, _, opts_block = prompt.partition("آپشنز:")
            stem = stem.strip()
            options = {m.group(1): m.group(2).strip() for m in OPT_RE.finditer(opts_block)}
            if len(options) < 4:
                skip(src, "fewer than 4 options")
                continue
            km = KEY_RE.search(r.get("completion") or "")
            if not km or km.group(1) not in options:
                skip(src, "correct key not found in completion")
                continue
            key = km.group(1)
            lic, upname, upurl, subject = ADAPT_LICENSE[source]
            rid = re.sub(r"[^A-Za-z0-9]+", "-", str(r.get("id"))).strip("-")
            row = base_row(
                code=f"MT6A-ADAPT-{rid}",
                dataset="abdullah693/adaption-urdu-edu-cultural-reasoning",
                dataset_url="https://huggingface.co/datasets/abdullah693/adaption-urdu-edu-cultural-reasoning",
                license_id=lic,
                upstream_name=upname, upstream_url=upurl,
                subject=subject, item_type="mcq",
                stem_ur=stem, answer_ur=options[key], class_level=0,
                tags={"upstream_id": r.get("id"), "upstream_source": source, "domain": r.get("domain"),
                      "adaptation_licence": "CC-BY-SA-4.0", "options_order": sorted(options)},
                source_note="Class unknown: no grade metadata. Assign a class before approval.",
                attribution_extra=f" · Upstream: {upname} ({lic}) · Adapted: CC-BY-SA-4.0",
            )
            row["_options"] = [{"label": k, "text": options[k], "is_correct": k == key, "sort_order": i}
                               for i, k in enumerate(sorted(options))]
            rows_out.append(row)
            ingested[f"{src}:{source}"] += 1


# ----------------------------------------------------------------------------- Source 3
def build_uqad() -> None:
    src = "UQuAD"
    path = RAW / "github" / "ahsanfarooqui_UQuAD---Urdu-Question-Answer-Dataset" / "UQAD.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for pid, para in data.items():
        qs = (para or {}).get("question") or {}
        for qid, qa in qs.items():
            q = (qa.get("question") or "").strip()
            answers = []
            for a in (qa.get("answer") or {}).values():
                s = str(a).strip()
                if s and s not in answers:
                    answers.append(s)
            if not q:
                skip(src, "empty question")
                continue
            if not answers:
                skip(src, "no answer")
                continue
            rows_out.append(base_row(
                code=f"MT6A-UQAD-{pid}-{qid}",
                dataset="ahsanfarooqui/UQuAD---Urdu-Question-Answer-Dataset",
                dataset_url="https://github.com/ahsanfarooqui/UQuAD---Urdu-Question-Answer-Dataset",
                license_id="CC0-1.0",
                upstream_name="UQuAD (Urdu paragraphs from Urdu Wikipedia, news and video transcripts, per authors)",
                upstream_url="https://github.com/ahsanfarooqui/UQuAD---Urdu-Question-Answer-Dataset",
                subject="Urdu", item_type="short",
                stem_ur=q, answer_ur=answers[0], class_level=0,
                tags={"upstream_paragraph": pid, "alt_answers": answers[1:4],
                      "context_not_stored": True,
                      "caveat": "question needs the source paragraph; paragraph text is NOT stored"},
                source_note="Class unknown. Context not stored. Assign a class before approval.",
                attribution_extra=" · Paragraph text not stored (upstream licences not verified)",
            ))
            ingested[src] += 1


# ----------------------------------------------------------------------------- Dedupe
def load_existing_stems() -> set[str]:
    con = sqlite3.connect(f"file:{BACKUP}?mode=ro", uri=True)
    try:
        out: set[str] = set()
        for en, ur in con.execute("SELECT stem_en, stem_ur FROM questions"):
            for s in (en, ur):
                n = norm_stem(s)
                if n:
                    out.add(n)
        return out
    finally:
        con.close()


def dedupe(rows: list[dict]) -> list[dict]:
    existing = load_existing_stems()
    seen: set[str] = set()
    kept = []
    for r in rows:
        keys = {norm_stem(r.get("stem_en")), norm_stem(r.get("stem_ur"))} - {""}
        if is_excluded(r.get("upstream_source_name")):
            skip(r["source_dataset"], "upstream on exclusion list")
            continue
        if keys & existing:
            skip(r["source_dataset"], "duplicate of existing bank stem (stem_en or stem_ur)")
            continue
        if keys & seen:
            skip(r["source_dataset"], "duplicate within this batch")
            continue
        seen |= keys
        kept.append(r)
    return kept


def main() -> None:
    build_gsm8k_urdu()
    build_adaption()
    build_uqad()
    before = Counter(r["source_dataset"] for r in rows_out)
    kept = dedupe(rows_out)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "candidates_hf_github.json").write_text(
        json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    report = {
        "generated_at": NOW,
        "built_before_dedupe": dict(before),
        "kept_after_dedupe": dict(Counter(r["source_dataset"] for r in kept)),
        "kept_by_licence": dict(Counter(r["license"] for r in kept)),
        "kept_by_item_type": dict(Counter(r["item_type"] for r in kept)),
        "ingested_counts": dict(ingested),
        "skips": dict(skips),
        "total_kept": len(kept),
    }
    (OUT / "build_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
