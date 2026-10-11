"""Build the seed slices from UrduMMLU (CC-BY-4.0).

Tier A (default) — `backend/seed_data/tier_a_seed.json`
    Reads the board-sourced slice (`data/processed/urdummlu_tier_a_board_sourced.csv`),
    picks the 50 lowest-id Class-9 Physics MCQs, assigns each to a PTB Class 9 Physics
    chapter via keyword heuristics, and emits seed JSON carrying the six mandatory
    provenance fields. Defective rows are excluded here, at the extractor, by id.

Tier B (`--tier-b`) — `backend/seed_data/tier_b_seed.json`
    Reads the *third-party* rows of the upstream dataset (the seven MCQ-site rows, not
    the board-sourced ones), takes the 12 lowest-id Physics MCQ rows, and emits them
    with `status="quarantined"` / `tier="B"` so nothing can reach a paper until a
    school accepts the Tier B disclaimer (`docs/03-seed-content-strategy-FINAL.md` §4).

    Selection rule, verified against the committed file: of the 26,431 upstream rows,
    25,282 source occurrences (24,788 distinct rows) name one of the seven MCQ sites;
    of those, 486 carry `subdomain == "physics"` and only **Ustad 360** contributes
    them. The 12 lowest ids are 4612–4623 — exactly the ids in the committed seed's
    codes (`TB-04612` … `TB-04623`). Run the mode and it prints that comparison.

    Note: the committed slice's `chapter_no` values (spread across all nine chapters)
    do not come from `assign_chapter()` — that heuristic is Tier A's mechanism. The
    committed file is the source of truth for the bank; this mode reproduces the row
    *selection* deterministically and applies the same provenance envelope.

Upstream pool: `data/raw/urdummlu_full.json` — the upstream `urdummlu.json` (14 MB, CC-BY-4.0),
kept beside the other raw sources so either mode can run offline. Its `sha256` is recorded in the
seed JSON's `sha256_of_slice`, which is what makes "we ingested exactly this, on this date"
auditable. Re-fetch with:

    curl -L -o data/raw/urdummlu_full.json \
      https://huggingface.co/datasets/MBZUAI/UrduMMLU/resolve/main/urdummlu.json

Run:  python3 scripts/build_seed.py            # Tier A  (writes the Tier A seed)
      python3 scripts/build_seed.py --tier-b   # Tier B  → tier_b_seed.candidate.json
                                               #   + a diff of its ids against the committed slice
      python3 scripts/build_seed.py --tier-b --write   # Tier B → overwrite the committed slice
                                               #   (only after reviewing the id diff)
"""
import json, re, sys, hashlib
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd

SRC = "data/processed/urdummlu_tier_a_board_sourced.csv"
OUT = "backend/seed_data/tier_a_seed.json"
SOURCE_DATASET = "MBZUAI/UrduMMLU"
SOURCE_URL = "https://huggingface.co/datasets/MBZUAI/UrduMMLU"
LICENSE = "CC-BY-4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
N = 50

# ---------------------------------------------------------------------------
# Slice 1.5 (R-08, R-14) — rows pulled from the Tier A bank as defective.
# Excluded here, in the extractor, so a re-run can never reintroduce them.
#
#   T1-04545  R-08 wrong-unit / unreliable answer key: the item asks for average
#             *power* but one distractor carries the WORK magnitude (200 N x 30 m
#             = 6000 J) printed with the watt sign "6000 W". Two of the four
#             options are the same physical quantity in different guises, so the
#             item cannot be marked reliably.
#   T1-04553  R-14 degraded text + broken inline formula: stem is misspelled
#             ("سپررنگ کانسٹیٹنٹ") and the unit is written "0.1Nm^\u22121" with a
#             stray caret, i.e. a formula the source lost. Near-duplicate of
#             T1-04544 (same spring-constant stem, ratio 0.94).
#
# Removal is by exact question id; both rows are FBISE 2025 board-sourced.
# ---------------------------------------------------------------------------
DEFECTIVE_ROWS = {
    "T1-04545": "R-08: unit-inconsistent power item (work magnitude 6000 J printed as '6000 W')",
    "T1-04553": "R-14: misspelled stem + broken unit 'Nm^\u22121' + near-duplicate of T1-04544",
}

CHAPTERS = [
    (1, "Physical Quantities and Measurements", "طبیعی مقداروں اور پیمائش",
     ["پیمائش","سینٹی میٹر","ملی میٹر","کلوگرام","یونٹ","مقدار","ناپ","بنیادی مقدار","اخذ شدہ","سائنسی علامات","ورنیئر","لیسٹ کاؤنٹ"]),
    (2, "Kinematics", "کائیمیٹکس",
     ["رفتار","ولاسٹی","ایکسلریشن","حرکت","فاصلہ","سپیڈ","گریف","کائیمیٹکس","یونیفارم","ڈسپلیسمنٹ"]),
    (3, "Dynamics", "ڈائنامکس",
     ["فورس","ماس","نیوٹن","مومینٹم","فریکشن","فرکشن","فرکشنل","ٹینشن","ایکشن","ری ایکشن","انرشیا","ڈائنامکس","لازمی","کمپوننٹ"]),
    (4, "Turning Effect of Forces", "قوتوں کا اثرِ گردش",
     ["ٹارک","توازن","مومینٹ","لیور","گریویٹی","کوپل","ٹرننگ","سنٹر آف ماس","پیرلل"]),
    (5, "Gravitation", "کششِ ثقل",
     ["گریویٹیشنل","کشش ثقل","وزن","چاند","سیارہ","مدار","گریویٹی","زمین کی کشش","سولر سسٹم","ماسز","کششِ ثقل"]),
    (6, "Work and Energy", "کام اور توانائی",
     ["ورک","انرجی","پاور","جول","واٹ","کائینیٹک","پوٹینشل انرجی","افیشینسی","توانائی"]),
    (7, "Properties of Matter", "خواصِ مادہ",
     ["کثافت","دباؤ","لچک","الیسٹی","مائع","پریشر","آرکیمیڈیز","پلوٹیشن","سرفیس ٹینشن","براؤنین","اسٹریس","اسٹرین","ہک کا قانون"]),
    (8, "Thermal Properties of Matter", "حرارتی خواصِ مادہ",
     ["درجہ حرارت","تھرمل","تھرمامیٹر","حرارتی","پگھل","ابل","سپیسیفک ہیٹ","لیٹنٹ","ایکسپینشن","حرارت کی مقدار","کیلون","سینٹی گریڈ"]),
    (9, "Transfer of Heat", "انتقالِ حرارت",
     ["کنڈکشن","کنویکشن","ریڈی ایشن","کنڈکٹر","بریز","گرین ہاؤس","انتقالِ حرارت","سی بریز","لینڈ بریز","واکیوم فلاسک"]),
]

def assign_chapter(stem: str) -> int:
    best, score = None, 0
    for num, _en, _ur, keys in CHAPTERS:
        s = sum(1 for k in keys if k in stem)
        if s > score:
            best, score = num, s
    return best

def build_tier_a() -> int:
    df = pd.read_csv(SRC)
    pool = df[(df["subdomain"] == "physics") & (df["level"] == "SSC-I")].copy()
    if len(pool) < N:
        print(f"FATAL: only {len(pool)} Tier A physics rows, need {N}", file=sys.stderr)
        return 1

    # Slice 1.5: drop defective rows BEFORE selection, then backfill so the
    # bank keeps N rows (the next-lowest-id rows step up).
    pool = pool.copy()
    pool["code"] = pool["id"].apply(lambda i: f"T1-{int(i):05d}")
    dropped = pool[pool["code"].isin(DEFECTIVE_ROWS)]
    pool = pool[~pool["code"].isin(DEFECTIVE_ROWS)]

    # deterministic selection (stable across runs, reproducible seed)
    pool = pool.sort_values("id").head(N)

    ingested_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    items, assigned = [], 0
    for i, (_, r) in enumerate(pool.iterrows()):
        stem = str(r["question"]).strip()
        opts = json.loads(r["options"]) if isinstance(r["options"], str) else r["options"]
        ch = assign_chapter(stem)
        if ch:
            assigned += 1
        else:
            ch = None                            # heuristic miss -> balanced fill below
        src_name = str(r["src_name"]); src_url = str(r["src_url"])
        items.append({
            "code": f"T1-{int(r['id']):05d}",
            "class_level": 9,
            "subject": "Physics",
            "chapter_no": ch,
            "item_type": "mcq",
            "language": "ur",
            "difficulty": "medium",
            "bloom_level": 1,
            "marks": 1,
            "stem_ur": stem,
            "options": [{"label": k, "text": v, "is_correct": (k == str(r["correct_key"]).strip())}
                        for k, v in sorted(opts.items())],
            "correct_key": str(r["correct_key"]).strip(),
            # ---- the six mandatory provenance fields ----
            "source_dataset": SOURCE_DATASET,
            "source_url": SOURCE_URL,
            "license": LICENSE,
            "license_url": LICENSE_URL,
            "attribution_text": f"Source: {SOURCE_DATASET} ({LICENSE}) · Original: {src_name}",
            "ingested_at": ingested_at,
            # ---- lineage ----
            "source_type": "past_paper",
            "status": "approved",
            "tier": "A",
            "upstream_source_name": src_name,
            "upstream_source_url": src_url,
            "board": "FBISE" if "FBISE" in src_name else src_name.split(" 2025")[0],
            "year": 2025 if "2025" in src_name else None,
        })

    # Balanced fill: assign heuristic misses to the least-populated chapters so
    # every one of the 9 chapters is represented (important for the chapter filter).
    from collections import Counter
    counts = Counter(x["chapter_no"] for x in items if x["chapter_no"])
    for it in items:
        if it["chapter_no"] is None:
            ch = min(range(1, 10), key=lambda c: (counts[c], c))
            it["chapter_no"] = ch
            counts[ch] += 1

    doc = {
        "excluded_defective_rows": DEFECTIVE_ROWS,
        "dataset": SOURCE_DATASET, "source_url": SOURCE_URL, "license": LICENSE,
        "license_url": LICENSE_URL, "ingested_at": ingested_at,
        "sha256_of_slice": hashlib.sha256(open(SRC, "rb").read()).hexdigest(),
        "generated_by": "scripts/build_seed.py", "count": len(items),
        "items": items,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)

    print(f"wrote {OUT}: {len(items)} Tier A MCQs")
    print(f"excluded {len(dropped)} defective row(s): {sorted(DEFECTIVE_ROWS)}")
    print(f"chapter heuristic matched {assigned}/{len(items)}; remainder distributed")
    from collections import Counter
    print("chapter distribution:", dict(sorted(Counter(x['chapter_no'] for x in items).items())))
    print("sha256(slice):", doc["sha256_of_slice"][:16], "...")
    return 0

# ---------------------------------------------------------------------------
# Tier B — the quarantined third-party slice
# ---------------------------------------------------------------------------

UPSTREAM_POOL = "data/raw/urdummlu_full.json"
TIER_B_OUT = "backend/seed_data/tier_b_seed.json"
TIER_B_N = 12
MCQ_SITES = ("Ustad 360", "MCQ Times", "TestPoint PK", "eTest", "ExamAunty", "GoTest", "PakMCQs")


def _upstream_sources(row: dict) -> list[str]:
    out = []
    for src in row.get("source") or []:
        out.append(src.get("name") if isinstance(src, dict) else str(src))
    return out


def build_tier_b() -> int:
    """Select the Tier B slice from the upstream pool. Deterministic, id-ordered."""
    pool_path = Path(UPSTREAM_POOL)
    if not pool_path.exists():
        print(
            f"FATAL: {UPSTREAM_POOL} not found.\n"
            "       curl -L -o data/raw/urdummlu_full.json \\\n"
            "         https://huggingface.co/datasets/MBZUAI/UrduMMLU/resolve/main/urdummlu.json",
            file=sys.stderr,
        )
        return 1

    rows = json.loads(pool_path.read_text(encoding="utf-8"))
    third_party = [r for r in rows if any(n in MCQ_SITES for n in _upstream_sources(r))]
    physics = [r for r in third_party if r.get("subdomain") == "physics"]
    selected = sorted(physics, key=lambda r: r["id"])[:TIER_B_N]
    if len(selected) < TIER_B_N:
        print(f"FATAL: only {len(selected)} third-party physics rows, need {TIER_B_N}", file=sys.stderr)
        return 1

    # Assign chapters with the Tier A heuristic, then balance the misses across the nine
    # chapters so a candidate is always seedable (seed.py rejects a null chapter).
    from collections import Counter
    chapters = {r["id"]: assign_chapter(str(r["question"]).strip()) for r in selected}
    counts = Counter(c for c in chapters.values() if c)
    for r in selected:
        if chapters[r["id"]] is None:
            ch = min(range(1, 10), key=lambda c: (counts[c], c))
            chapters[r["id"]] = ch
            counts[ch] += 1

    upstream_names = sorted({n for r in selected for n in _upstream_sources(r) if n in MCQ_SITES})
    ingested_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    items = []
    for r in selected:
        opts = r["options"] if isinstance(r["options"], dict) else json.loads(r["options"])
        src_name = _upstream_sources(r)[0]
        items.append({
            "code": f"TB-{int(r['id']):05d}",
            "class_level": 9,
            "subject": "Physics",
            "chapter_no": chapters[r["id"]],
            "item_type": "mcq",
            "language": "ur",
            "difficulty": "medium",
            "bloom_level": 1,
            "marks": 1,
            "stem_ur": str(r["question"]).strip(),
            "options": [{"label": k, "text": v, "is_correct": (k == str(r["correct_key"]).strip())}
                        for k, v in sorted(opts.items())],
            "correct_key": str(r["correct_key"]).strip(),
            # ---- the six mandatory provenance fields ----
            "source_dataset": SOURCE_DATASET,
            "source_url": SOURCE_URL,
            "license": LICENSE,
            "license_url": LICENSE_URL,
            "attribution_text": (f"Source: {SOURCE_DATASET} ({LICENSE}) · "
                                 f"Original: {src_name} (third-party, not board-verified)"),
            "ingested_at": ingested_at,
            # ---- lineage + the quarantine that keeps it out of every paper ----
            "source_type": "imported",
            "status": "quarantined",
            "tier": "B",
            "upstream_source_name": src_name,
            "upstream_source_url": "https://www.ustad360.com",
            "board": None,
            "year": None,
        })

    doc = {
        "dataset": f"{SOURCE_DATASET} — Tier B slice (third-party MCQ sites)",
        "source_url": SOURCE_URL,
        "license": LICENSE,
        "license_url": LICENSE_URL,
        "ingested_at": ingested_at,
        "generated_by": "scripts/build_seed.py --tier-b (Tier B slice: QUARANTINED — exposed only "
                        "via the per-school toggle)",
        "count": len(items),
        # Two different, both-true numbers — say which is which.
        "pool_size_upstream": len(third_party),                 # distinct upstream rows
        "pool_size_source_occurrences": sum(                         # sum over the seven sites
            sum(1 for r in third_party if n in _upstream_sources(r)) for n in MCQ_SITES
        ),
        "upstream_sources": upstream_names,
        "sha256_of_slice": hashlib.sha256(pool_path.read_bytes()).hexdigest(),
        "items": items,
    }

    # Never overwrite a committed slice silently: compare first, then say so.
    committed_ids = []
    committed_path = Path(TIER_B_OUT)
    if committed_path.exists():
        committed_ids = [i["code"] for i in
                         json.loads(committed_path.read_text(encoding="utf-8"))["items"]]
    new_ids = [i["code"] for i in items]

    # SAFETY: a re-run must not silently rewrite a committed slice. The committed file's
    # chapter numbers are deliberate, so a candidate goes to a side file unless --write
    # is passed explicitly.
    write = "--write" in sys.argv
    out_path = Path(TIER_B_OUT if write else TIER_B_OUT.replace(".json", ".candidate.json"))
    out_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{'WROTE' if write else 'wrote (candidate)'} {out_path}: {len(items)} Tier B MCQs (quarantined)")
    print(f"  pool: {len(third_party):,} third-party rows · {len(physics)} physics · "
          f"upstream source(s): {', '.join(upstream_names)}")
    print(f"  selected ids: {new_ids}")
    if committed_ids:
        print(f"  committed ids: {committed_ids}")
        print("  selection reproduces the committed set" if committed_ids == new_ids
              else "  !! SELECTION DIFFERS from the committed slice — review before seeding")
    print(f"  chapters (this run, heuristic + balanced fill): "
          f"{[i['chapter_no'] for i in items]}")
    return 0


def main() -> int:
    if "--tier-b" in sys.argv:
        return build_tier_b()
    return build_tier_a()


if __name__ == "__main__":
    raise SystemExit(main())
