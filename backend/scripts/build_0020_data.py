"""Build migrations/data/0020_urdummlu_options.json (MEGA production turn Phase 1, R-77).

Reads the raw UrduMMLU dump (data/raw/urdummlu_full.json, read-only) and the committed 0017 draft
data (migrations/data/0017_mt5_drafts.json). For every UrduMMLU row that 0017 wrote, it looks for
the raw item with the same `stem_ur`, and keeps its four options and the correct key.

The output is a small extract, so migration 0020 never needs the raw file, and the bundle does not
have to carry the 26,000-row dump. Rows with no usable raw match are listed under `unmatched` and
will be tagged needs_review by the migration.

Usage: python scripts/build_0020_data.py
"""
import json
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
RAW = HERE.parent / "data" / "raw" / "urdummlu_full.json"
DRAFTS = HERE / "migrations" / "data" / "0017_mt5_drafts.json"
OUT = HERE / "migrations" / "data" / "0020_urdummlu_options.json"
SOURCE = "MBZUAI/UrduMMLU"


def norm(s: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", s or "").split())


def raw_options(item: dict):
    opts = item.get("options") or {}
    key = item.get("correct_key")
    if len(opts) != 4 or key not in opts or set(opts) != {"A", "B", "C", "D"}:
        return None
    return [{"label": k, "text": opts[k], "is_correct": k == key, "sort_order": i}
            for i, k in enumerate(sorted(opts))]


def main() -> None:
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    by_exact = defaultdict(list)
    by_norm = defaultdict(list)
    for it in raw:
        q = it.get("question")
        if not q:
            continue
        by_exact[q].append(it)
        by_norm[norm(q)].append(it)

    drafts = json.loads(DRAFTS.read_text(encoding="utf-8"))["rows"]
    mmlu = [r for r in drafts if r.get("source_dataset") == SOURCE]
    matched, unmatched = [], []
    for r in mmlu:
        stem = r.get("stem_ur") or ""
        hits, how = by_exact.get(stem, []), "exact"
        if not hits:
            hits, how = by_norm.get(norm(stem), []), "nfkc"
        if not hits:
            unmatched.append({"code": r["code"], "stem_ur": stem, "reason": "no raw UrduMMLU item with this stem_ur"})
            continue
        variants = {json.dumps(raw_options(h), ensure_ascii=False, sort_keys=True) for h in hits}
        if len(variants) != 1 or raw_options(hits[0]) is None:
            unmatched.append({"code": r["code"], "stem_ur": stem,
                              "reason": "raw items with this stem disagree or have no 4 usable options"})
            continue
        opts = raw_options(hits[0])
        correct = [o for o in opts if o["is_correct"]]
        if len(correct) != 1:
            unmatched.append({"code": r["code"], "stem_ur": stem, "reason": "not exactly one correct option"})
            continue
        ans = r.get("answer_ur")
        if ans and norm(ans) != norm(correct[0]["text"]):
            unmatched.append({"code": r["code"], "stem_ur": stem,
                              "reason": "bank answer_ur does not match the raw correct option"})
            continue
        matched.append({"code": r["code"], "stem_ur": stem, "match": how,
                        "raw_id": hits[0].get("id"), "options": opts})

    doc = {
        "source": "data/raw/urdummlu_full.json matched by stem_ur to migrations/data/0017_mt5_drafts.json",
        "dataset": SOURCE,
        "count_drafts": len(mmlu),
        "count_matched": len(matched),
        "count_unmatched": len(unmatched),
        "rows": matched,
        "unmatched": unmatched,
    }
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {OUT}: drafts={len(mmlu)} matched={len(matched)} unmatched={len(unmatched)}")


if __name__ == "__main__":
    sys.exit(main())
