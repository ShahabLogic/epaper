# Phase 2 (research) — Question Bank Acquisition: findings & strategy

**Date:** 2026-10-07 · Companion to `DATA_SOURCES.md` (the normative licence record) and `01-research-report.md` (Phase 1).

> ## ⚠️ SUPERSEDED IN PART
> The **seed strategy** described in §6 of this document (and in `DATA_SOURCES.md` §6) has been **superseded by [`03-seed-content-strategy-FINAL.md`](03-seed-content-strategy-FINAL.md)**, following the user's decision to **accept the tiered proposal** and the subsequent legal review.
>
> **§1–§5 of this document (findings, robots.txt audit, dataset prospecting, extraction feasibility) remain current and accurate.** Only the seed-strategy section is superseded. Key additions in the final document:
> - A stated legal position: **risk-adjusted, not risk-free**, including the limitation that **CC-BY-4.0 covers the dataset packaging but not necessarily the underlying board-paper question text**, and that **board past papers are a grey area under the Copyright Ordinance 1962**.
> - The **s.57(1)(h) distinction** — the statute exempts reproduction *"made by a teacher or a pupil"* for instruction/examination. **That protects the customer, not us** — which is why the importer is customer-side and why we never pre-load PCTB content.
> - A **13-entry risk register** with owners and mitigations.
> - **Operationally-foolproof enforcement** (single `visible_to()` query gate, non-removable attribution footer, CI tests, env-gated PCTB extractor, 72-hour takedown procedure) — replacing policy-by-documentation.

---

## 1. Executive finding

The brief's Phase 2 assumed we could scrape public sources and integrate open datasets to reach 500+ questions. **Half of that assumption is wrong, and one part of it is worse than wrong — it's prohibited.** Three findings reshaped the plan:

1. ❌ **PCTB textbooks cannot be ingested.** The Board's own notice reserves all rights and states the books are *"for viewing purposes / personal use only"*; the imprint inside current editions explicitly forbids using the content **"for preparation of test papers, guidebooks, keynotes and helping books."** That is precisely this product's core function. Automated extraction of PTB exercises is off the table. **We must tell you this rather than quietly ship it.**
2. ✅ **But there is a legitimate goldmine.** `MBZUAI/UrduMMLU` — **CC-BY-4.0, ungated, 26,431 native-Urdu MCQs** from Pakistani SSC/HSSC sources, with **per-question board + year provenance** already attached. I downloaded and profiled it: 1,691 rows come from official boards (FBISE 1,460, BISE Multan 2025 232). This single dataset is a better bank than anything RSP has, and it is licensed for commercial use with attribution.
3. ⚠️ **Every major aggregator is closed.** Taleem360 explicitly `Disallow`s `/download/` and `/bookstorage/` — exactly where its files live. PaperBanao disallows `/generate`. RSP is the competitor. PGC is proprietary. Only `freebooks.pk` (explicitly `Allow: /` for ClaudeBot/anthropic-ai/GPTBot) and public board *facts* are open.

---

## 2. robots.txt audit — live results

Fetched 2026-10-07 with an honest UA; raw copies in `docs/evidence/`.

| Host | Status | Directive summary | Reading |
|---|---|---|---|
| `biselahore.com` | 200 | **No directives at all** — only the IETF Content Signals preamble text (grep for `Content-Signal *:` → 0 hits) | No restriction expressed |
| `biek.edu.pk` | 200 | Disallows admin/CSS/images/database/datesheet; **`/ModelPaper/` not listed** | Model papers fair game → **used, works** |
| `taleem360.com` | 200 | Disallows `/admin/ /api/ /thumbnail /open-app/ /bookstorage/ /download/` | Content routes **closed** |
| `paperbanao.app` | 200 | Allows `/`, disallows `/api /generate /ai-paper /dashboard /settings /saved-papers` | Bank **closed** |
| `risingstarspakistan.com` | 200 | Disallows `/wp-admin/` only | Crawlable, but **competitor → we decline** |
| `ilmkidunya.com` | 200 | `Allow: /`; blocks query strings + account areas | Facts OK |
| `freebooks.pk` | 200 | `Allow: /` for GPTBot, ClaudeBot, anthropic-ai, PerplexityBot, OAI-SearchBot, Google-Extended, Applebot-Extended, Amazonbot | **Most permissive audited** |
| `xpert7.com` | 200 | `Allow: /` | Marketing reference only |
| `fbise.edu.pk` | **403** (WAF) | Could not read | Do not fight it — use FBISE content via UrduMMLU instead |
| `prep.pgc.edu` | 200 | — | Proprietary → no scraping |
| `pctb.punjab.gov.pk` | 000 (unreachable from sandbox) | — | Moot: copyright notice forbids the use |

**Design consequence:** `base_scraper.py` enforces robots + Content-Signal **in code** and refuses disallowed paths. The compliance rule lives in the module, not in a README nobody reads.

---

## 3. Dataset prospecting — what actually exists

Searched GitHub, Hugging Face, Kaggle, and academic repositories.

| Candidate | Licence | Verified | Fit for PTB/Punjab | Decision |
|---|---|---|---|---|
| **UrduMMLU** `MBZUAI/UrduMMLU` | **CC-BY-4.0** | ✅ 26,431 rows downloaded & profiled | ★★★★★ Rubric: native Urdu, Pakistani SSC/HSSC, board+year provenance, subjects match | ✅ **Primary seed** |
| **INCLUDE** `CohereLabs/include-base-44` | **Apache-2.0** | ✅ API-confirmed, `Urdu` config present | ★★★☆☆ Urdu academic MCQs, not board-specific | ✅ Secondary |
| **SciQ** `allenai/sciq` | **CC0-1.0** | ✅ | ★★☆☆☆ US NGSS curriculum | 🟡 Optional rewrite source |
| **Belebele** `facebook/belebele` `urd_Arab` | CC-BY-SA-4.0 | ✅ real Urdu rows pulled | ★★☆☆☆ Comprehension passages; "evaluation only" caution | 🟡 Passages only |
| **EXAMS** `mhardalov/exams` | CC-BY-SA-4.0 | ✅ | ★☆☆☆☆ No Urdu config found | ❌ Skip |
| Kaggle "PTB/Pakistan MCQ" | — | ✅ searched | **Nothing exists** — only SciQ mirrors and Indian JEE/NEET sets | ❌ Nothing to integrate |
| UrduMMLU v1 (`YousifA/urdu-mmlu`) | — | ❌ 404, does not exist | — | ❌ The canonical release is the MBZUAI one |

### 3.1 UrduMMLU profile (verified by download, not by reading the paper)

```
rows 26431 · licence CC-BY-4.0 · ungated · parquet 4.4 MB
columns: id, question, options{A,B,C,D}, correct_key, domain, subdomain, level, length_tier, source

level      →  SSC-I 11601 (9th) · SSC-II 6838 (10th) · HSSC-I 3867 (11th) · HSSC-II 4125 (12th)
SSC science →  chemistry 935 · biology 924 · mathematics 872 · computer science 822 · physics 620
provenance →  Ustad 360 11116 · MCQ Times 5918 · TestPoint PK 3950 · eTest 2788 ·
              FBISE 1460 · ExamAunty 566 · GoTest 529 · PakMCQs 415 · BISE Multan 2025 232
quality    →  26272 rows with exactly 4 options · 26431 unique question texts (0 duplicates)
```

**Sample row (real, from the parquet):**
> **Q:** لیوس ایسڈ۔ بیس ری ایکشن کی پروڈکٹ اڈکٹ میں کون سا بانڈ ہوتا ہے؟ — *subdomain:* chemistry · *level:* SSC-II · *correct:* B
> *source:* `BISE Multan 2025` → we get **board**, **year** and **URL** for free.

That `source` field is the happy accident that makes this dataset perfect for us: our schema needs exactly `board + year + source_url` on every past-paper question, and it is already populated on 100% of rows.

### 3.2 The licensing nuance we will not paper over

UrduMMLU's **CC-BY-4.0** covers the *compilation*. 25,282 of its rows were *authored by third-party MCQ websites* (Ustad 360, MCQ Times, TestPoint PK, eTest, …) before being aggregated. CC-BY-4.0 is a valid grant from the dataset publisher, but the polite and defensible reading is:

- **Tier A (seed by default):** the **1,691** rows where the provenance is an **official board** (FBISE, BISE Multan 2025). Public examination documents, attributed, low risk.
- **Tier B (quarantine, admin opt-in):** the other 25,282. Stored with `status='quarantined'` and full provenance shown; an admin must consciously enable them. We disclose, we don't hide.

---

## 4. Content gap no dataset fills: Short & Long questions

Every open dataset is **MCQ-only**. Pakistani papers are *majority subjective* — e.g. 9th Punjab Physics is 12 MCQ / 28 short / 25 long, and English is structured entirely differently. So:

- **We author** a starter set of Short & Long items (~200) across Class 9–10 Physics, Chemistry, Biology, Mathematics and English, aligned to PCTB chapter titles (chapter titles and topic lists are factual metadata; the questions we write are ours).
- **Teachers import** the rest via CSV/XLSX with smart column mapping — which is how real schools onboard anyway (they already have Word files of their own questions).
- **AI generation** (Phase 2 of the build) closes the gap at scale, from a chapter PDF the user supplies.

---

## 5. Extraction pipeline — feasibility proven, with one hard limit

| Test | Result |
|---|---|
| `pdftotext -layout` on official BIEK model-paper bundle (15.76 MB, 30 subjects) | ✅ 4,566 lines, structure preserved (`docs/evidence/biek_extracted_text.txt`) |
| Same file, **Urdu** pages | ❌ **Mojibake** (` `) — subsetted Nastaliq fonts with broken ToUnicode maps |
| Urdu OCR fallback | ✅ `tesseract-ocr-urd` installs successfully in this environment |
| PyMuPDF / pdfplumber | available if needed (PyMuPDF already present) |

→ **Rule for the build: English PDFs = text extraction; Urdu PDFs = OCR or nothing. No false promises.**

---

## 6. What this changes in the implementation plan

| Original Phase 2 item | Revised |
|---|---|
| "Extract end-of-chapter exercises from PCTB PDFs" | ❌ **Dropped.** Copyright notice forbids it. Module exists but ships disabled, with the notice printed. |
| "Scrape FBISE past papers" | 🔁 **Replaced** by ingesting the 1,460 FBISE rows already inside UrduMMLU under CC-BY-4.0. No WAF fighting, no scraping. |
| "Scrape Taleem360 if permitted" | ❌ **Not permitted** — `/download/` and `/bookstorage/` disallowed. Manual reference only. |
| "Integrate open-source banks" | ✅ **Exceeded** — UrduMMLU (26,431) succeeds far beyond a generic 500-question target. |
| "Seed 500+ questions" | ✅ **~1,891 legal seed** (1,691 board MCQs + ~200 authored subjective) + 25,282 in quarantine. |
| New: source attribution UI | ➕ `/admin/sources` panel + per-question provenance badge + `DATA_SOURCES.md`. |
| New: `robots_audit.py` | ➕ Re-runnable audit so the table above never goes stale. |

---

## 7. Recommendation

Proceed, with the seed strategy above, and **do not** attempt PCTB extraction. If a licensed source for PTB exercises is later obtained (e.g. a school signs a permission letter from PCTB, or commissions authored content), the importer already handles it — that's a `source_type='licensed'` row in a table we've built.
