# DATA_SOURCES.md — Source Audit, Licences & Legal Status

**Last audited:** 2026-10-07 (live `robots.txt` fetches; evidence copies in `docs/evidence/`)
**Auditor:** automated agent, with the checks reproduced below so you can re-verify.

> **The one-line summary:** Pakistan's official textbooks are **not** open-licence, and the biggest aggregators **explicitly forbid** bulk download. The one genuinely usable, properly-licensed Pakistani question bank is **UrduMMLU (CC-BY-4.0, 26,431 board-exam MCQs in Urdu, with per-question board+year provenance)**. Our plan is built around that, plus authored content and teacher uploads.

---

---

## 0. Source register (consolidated) — every source, one table

The single authoritative list. Everything below is either **active** (content we hold and
serve), **quarantined** (held, but invisible and unusable until a school opts in),
**reference** (cited, never ingested), or **disabled** (deliberately not used).

| Name | URL | Licence | What we take | What we refuse | Status |
|---|---|---|---|---|---|
| **MBZUAI/UrduMMLU** | https://huggingface.co/datasets/MBZUAI/UrduMMLU | CC-BY-4.0 | The board-traceable MCQ slice (Tier A) — 50 questions shipped, each with per-row provenance | The 25,282-row Tier B slice is **not** served by default (see below) | **Active** (Tier A) |
| **FBISE** (Federal Board) | https://www.fbise.edu.pk | Publicly released board paper — no formal licence granted | Past-paper MCQs, reached only *via* UrduMMLU's Tier A slice, low volume, attributed | Nothing directly scraped; no bulk harvesting of board sites | **Active** (via UrduMMLU) |
| **BISE Multan** | https://bisemultan.edu.pk | Publicly released board paper | Past-paper MCQs via UrduMMLU's Tier A slice | No scraping — `robots.txt` checked and recorded | **Active** (via UrduMMLU) |
| **Ustad 360** | https://www.ustad360.com | None granted to us — third-party authored text | Physics-9 MCQs, **12 rows only**, inside the quarantined Tier B pool | Serving it to any school that has not accepted the liability disclaimer | **Quarantined** |
| **MCQ Times** | https://www.mcqtimes.com | None granted to us | Registered as a Tier B candidate pool | Currently 0 rows held; nothing served | **Quarantined** (candidate) |
| **TestPoint PK** | https://www.testpoint.pk | None granted to us | Registered as a Tier B candidate pool | Currently 0 rows held | **Quarantined** (candidate) |
| **eTest** | https://www.etest.pk | None granted to us | Registered as a Tier B candidate pool | Currently 0 rows held | **Quarantined** (candidate) |
| **ExamAunty** | https://www.examaunty.com | None granted to us | Registered as a Tier B candidate pool | Currently 0 rows held | **Quarantined** (candidate) |
| **GoTest** | https://www.gotest.pk | None granted to us | Registered as a Tier B candidate pool | Currently 0 rows held | **Quarantined** (candidate) |
| **PakMCQs** | https://www.pakmcqs.com | None granted to us | Registered as a Tier B candidate pool | Currently 0 rows held | **Quarantined** (candidate) |
| **BISE Attock** | `biseatd.edu.pk` (SLO model paper, Table of Specification, marking scheme) | Board-published document — **cited, not reproduced** | The **marking scheme only**: section structure, marks, chapter weightings. Transcribed as a pattern. | The questions themselves. We transcribe the scheme, never the paper. | **Reference** |
| **Authored content (this project)** | — | Our own original work | 87 questions written for this project | n/a | **Active** |
| **Teacher-imported content** | Uploaded by the school as CSV/XLSX | The school's own — we assert no rights | Whatever the school uploads, stored under its own tenant | We claim no licence over it; it is never shared across tenants | **Active** |
| **AI-generated content** (Slice 6) | Generated at runtime from a passage **the school supplies** | School-owned original (AI-assisted) | Teacher-approved items only — drafts are structurally invisible | Anything not approved by a human; anything generated without source text to ground against | **Active** (gated) |
| **PCTB** (Punjab Curriculum & Textbook Board) | https://pctb.punjab.gov.pk/download_books | *Restricted* — viewing/personal use only | **Nothing** | Everything. The imprint forbids preparing test papers — the core function of this product. Extractor disabled and env-gated; a test fails the build if the flag appears. | **Disabled** — hard blocker, never ingested |
| **model-paper.com** | — | n/a | **Nothing** | Everything — it is PSEB Mohali, the *Indian* Punjab board. Wrong jurisdiction; never cite. | **Disabled** |
| **Prep by PGC / commercial banks** | — | Proprietary | **Nothing** | Everything | **Disabled** |

### Status vocabulary

- **Active** — content is held and served to schools.
- **Quarantined** — content is held but invisible and undrawable; Tier B requires a
  per-school, versioned, logged liability acceptance before it can be used at all.
- **Reference** — cited for facts (a marking scheme); no question text is ingested.
- **Disabled** — deliberately not used, with the reason published on `/licenses`.

### Robots.txt and terms, checked per domain

Recorded during Phase 2 and re-checked at each re-audit. `freebooks.pk` is the most
permissive audited (`Allow: /` for GPTBot, ClaudeBot, anthropic-ai, OAI-SearchBot,
Google-Extended). `biek` and `bisemultan` return `200`; `biseatd` and `bisesargodha`
return `404` (no robots file — treated as "no stated restriction, but no grant either").
Where a site forbids it, we do not scrape it; we use it as a manual reference and cite
the document.

---

---

## 1. Method (how each row was checked)

1. `curl` the domain's `/robots.txt` with an honest User-Agent, recorded HTTP status and directives.
2. Read the site's own copyright / terms page where one exists.
3. Confirm the actual asset is reachable (not just the landing page).
4. Record verdict as one of: ✅ **Permitted** · 🟡 **No restriction expressed / facts only** · ❌ **Forbidden or unsafe**.

Rate limit for all future fetching: **1 request / 2 s, max 1 concurrent, honest User-Agent, cache raw responses in `data/raw/`.**

---

## 2. Official / government sources

| Source | robots.txt (live) | Copyright / terms | Verdict |
|---|---|---|---|
| **PCTB — Punjab Curriculum & Textbook Board**<br>`pctb.punjab.gov.pk/download_books` | Not retrievable from sandbox (HTTP 000); irrelevant given the terms below | **"All rights of these books are reserved. No part of these textbooks may be reproduced, distributed, or transmitted in any form or by any means, without the prior written permission of the Publisher / Punjab Curriculum & Textbook Board. These books are available for viewing purposes / personal use only."** The imprint printed inside newer editions adds: content may not be *"used for preparation of test papers, guidebooks, keynotes and helping books."* | ❌ **DO NOT INGEST**<br>The board's own notice forbids exactly this use case (test-paper preparation). No automated extraction, no redistribution of textbook exercises. Human classroom copying by a teacher is their own affair; we will not build a pipeline for it, and we will not ship extracted PTB exercise text. |
| **FBISE — Federal Board**<br>`fbise.edu.pk` | `robots.txt` → **HTTP 403** (WAF). Homepage → HTTP 200 with a browser UA. Direct PDF link → **403** to a scripted client. | Papers are published publicly for students | ⚠️ **Do not scrape.**<br>We do not need to: **1,460 FBISE questions are already available to us as CC-BY-4.0 rows inside UrduMMLU** (verified below). Baking FBISE content in via that licence is cleaner than fighting a WAF. Model papers may be *manually* downloaded by an admin to verify pattern facts. |
| **BISE Karachi (BIEK)**<br>`biek.edu.pk` | HTTP 200. Disallows `/adminit…`, `/institute…`, `/cgi-bin/`, `/aspnet_client/`, `/database`, `/css`, `/Results-2020`, `/datesheet`, `/images`, `/BIEK_Admin`. **`/ModelPaper/` is NOT disallowed.** | Public model papers issued for students | ✅ **Permitted.**<br>Verified: fetched `MODEL-PAPER-2025.pdf` (15.76 MB, HTTP 200), 30 subject papers incl. Urdu, English, Sindhi, Islamiat, Pak Studies, Maths, Physics, Chemistry, Botany, Zoology, CS. Extraction probe: `docs/evidence/biek_extracted_text.txt`. Use for **pattern facts + structural verification**, with attribution. |
| **BISE Lahore**<br>`biselahore.com` | HTTP 200, 1,248 bytes. **Contains zero directives** — only the IETF "Content Signals" explanatory preamble. Grep for `Content-Signal *:` → **0 matches**. Full copy: `docs/evidence/biselahore_robots.txt`. | Public board site | 🟡 **No restriction expressed.**<br>Low-rate fetching of published pairing schemes / model papers is technically unobjected. We take **facts** (marks distribution, chapter pairing) and cite the source; we do not mirror their documents. |
| **Other Punjab BISEs** (Multan, Rawalpindi, Faisalabad, Sargodha, Gujranwala, Sahiwal, Bahawalpur, DG Khan) | Not individually audited | Pattern data is published publicly | 🟡 **Facts only**, cite source, low rate. BISE Multan content already reaches us legitimately via UrduMMLU (232 rows, `BISE Multan 2025`). |
| **data.gov.pk** (Open Data Portal) | HTTP 404 for robots | Government open data | ⚪ **Nothing usable found** — no education question-bank dataset. |

---

## 3. Aggregators / commercial sites

| Source | robots.txt (live) | Notes | Verdict |
|---|---|---|---|
| **Taleem360**<br>`taleem360.com` | HTTP 200. `Disallow: /admin/  /api/  /thumbnail  /open-app/  /bookstorage/  /download/` | The disallowed paths are **exactly where the files live** | ❌ **Off-limits for content.** Their robots specifically closes the download/book storage routes. Manual reference for structure only; no automated collection. |
| **Rising Stars Pakistan**<br>`risingstarspakistan.com` | HTTP 200. Disallows only `/wp-admin/` (allows `admin-ajax.php`) | The product we are cloning; its bank sits behind the generator | ❌ **Do not scrape.** Public pages are crawlable, but harvesting a competitor's question bank is commercially hostile and ToS-risky. Used strictly as a **feature/UX reference**. |
| **PaperBanao**<br>`paperbanao.app` | HTTP 200. `Allow: /` then `Disallow: /api /login /register /dashboard /settings /administrator /generate /ai-paper /saved-papers` | The bank is behind `/generate` | ❌ Question bank **off-limits**. Public marketing pages only (used in the competitor comparison). |
| **Xpert7 TestGen**<br>`xpert7.com` | HTTP 200. `Allow: /` | Registered commercial product | ❌ No content collection. Feature comparison only. |
| **Prep by PGC**<br>`prep.pgc.edu` | HTTP 200 (1,964 bytes of directives) | Proprietary — 5,000+ MCQs, 4,000+ short, 1,000+ long | ❌ **Do not scrape.** Manual structural reference only (they validate that a large bank is the product's real value). |
| **ilmkidunya**<br>`ilmkidunya.com` | HTTP 200. `Allow: /`, disallows query strings, `/admin/`, `/account/`, `/user/`, `/login/`, `/dashboard/`, `/tag/` | Publishes pairing schemes & marks distributions | 🟡 Pairing-scheme **facts** from public pages are fine (facts aren't copyrightable). Do not copy their notes or PDFs. |
| **freebooks.pk** | HTTP 200. `Allow: /` explicitly for **GPTBot, OAI-SearchBot, ChatGPT-User, ClaudeBot, Claude-Web, anthropic-ai, PerplexityBot, Perplexity-User, Google-Extended, Applebot-Extended, Amazonbot** | Publishes Punjab **and AJK** pairing schemes | ✅ **Most permissive site audited.** Used for pairing-scheme facts. We still take facts + cite, rather than mirror whole documents. |
| **Zahid Notes / Hira Academy / 9thclassresult.ac.pk** | Not individually audited | Publish paper patterns/schemes | 🟡 Facts only, cite, low rate. |

---

## 4. Open-source code & datasets (the legally clean path)

### 4.1 ✅ PRIMARY — UrduMMLU (`MBZUAI/UrduMMLU`)

**I verified this end-to-end, not just read about it.**

| Property | Verified value |
|---|---|
| Licence | **CC-BY-4.0** (commercial use permitted **with attribution**) |
| Gating | **Not gated**, not private — anonymous download works |
| Rows | **26,431** |
| Format | parquet — `https://huggingface.co/api/datasets/MBZUAI/UrduMMLU/parquet/default/test/0.parquet` (4.4 MB) |
| Columns | `id, question, options{A..D}, correct_key, domain, subdomain, level, length_tier, source` |
| Language | **Native Urdu** (not translated) |
| Provenance | **100% of rows** carry `{name, url}` — the board name + year, or the source website |

**Class coverage (SSC/HSSC maps directly onto our classes):**

| Level | Our class | Rows |
|---|---|---|
| SSC-I | 9th | 11,601 |
| SSC-II | 10th | 6,838 |
| HSSC-I | 11th | 3,867 |
| HSSC-II | 12th | 4,125 |

**Subject coverage relevant to our seed target (SSC levels):**

| Subject | Rows | Subject | Rows |
|---|---|---|---|
| Physics | 620 | Biology | 924 |
| Chemistry | 935 | General Science | 924 |
| Mathematics | 872 | Computer Science | 822 |
| Islamic Studies | 1,247 | Pakistan Studies | 1,177 |
| Urdu Literature | 5,744 | Urdu Language | 1,497 |

**Provenance split — this is the detail that matters legally:**

| Provenance | Rows | Our treatment |
|---|---|---|
| **Official boards:** `FBISE` 1,460 + `BISE Multan 2025` 232 | **1,691** | **Tier A — seeded by default.** Public board exam questions, attributed, board+year tagged. |
| **Third-party MCQ sites:** `Ustad 360` 11,116 · `MCQ Times` 5,918 · `TestPoint PK` 3,950 · `eTest` 2,788 · `ExamAunty` 566 · `GoTest` 529 · `PakMCQs` 415 | 25,282 | **Tier B — imported to a quarantine table, admin opt-in.** The *dataset* is CC-BY-4.0, but the underlying text was authored by those sites. We expose full provenance and do **not** publish them into the shared bank until an admin accepts responsibility. |

**Quality checks performed:** 26,272 / 26,431 rows have exactly 4 options; **26,431 unique question texts (zero duplicates)**; `length_tier` and `subdomain` present for filtering.

> ⚠️ **Honest limitation:** UrduMMLU is **MCQ-only**. It gives us a huge, well-licensed objective bank but contributes **nothing** to Short/Long questions. Those must be authored (see §6).

### 4.2 ✅ Secondary — INCLUDE (`CohereLabs/include-base-44`)

Licence **Apache-2.0** (verified via HF API), 91 language configs, **a `Urdu` config exists**, 22,637 MCQ items total across 57 academic/professional topics. Use as a supplementary Urdu academic bank; per-item PTB syllabus fit must be judged by a teacher (it is exam-derived but not Pakistan-board-specific).

### 4.3 🟡 Marginal — evaluated and mostly rejected

| Dataset | Licence | Verdict |
|---|---|---|
| `allenai/sciq` | **CC0-1.0** (public domain) | Legally the cleanest of all, but it is US Next-Generation Science Standards content. Heavy rewriting would be needed for PTB alignment → **optional, low priority.** |
| `facebook/belebele` (`urd_Arab`) | CC-BY-SA-4.0 | **Verified loading real Urdu rows.** But it is a *reading-comprehension benchmark* ("evaluation only" caution) and its passages are FLORES/civics translations → acceptable for comprehension-passage items with attribution, **not** for building a syllabus bank. |
| `mhardalov/exams` | CC-BY-SA-4.0 | 136,082 rows, 16 languages — **no Urdu/Pakistan config confirmed** → skip. |
| Kaggle ("Pakistan education MCQ", "PTB questions") | varies | **Searched: no Pakistan/PTB-specific MCQ dataset exists on Kaggle.** Only mirrors of SciQ and Indian JEE/NEET sets. Nothing to integrate. |

### 4.4 ✅ Open-source code (ideas & formats, not content)

| Project | Licence | What we take |
|---|---|---|
| [`Ahtsham25/Test-Maker-By-Shami-Academy`](https://github.com/Ahtsham25/Test-Maker-By-Shami-Academy) | OSS (Kotlin/Compose, Urdu docs) | **Data layout pattern**: `index.json → class_9/subjects.json → physics/chapters.json → ch1/{mcq,short,long}.json`. We adopt this as our **seed/import JSON format**. Its own sample data is tiny (3 MCQs) — we take the *shape*, not the content. Also confirms real demand for a Nastaliq RTL paper tool. |
| [`Niraj-Kamdar/question-paper-generator`](https://github.com/Niraj-Kamdar/question-paper-generator) | MIT | Constraint-based selection (difficulty, cognitive level, unit-wise marks, question type) + the **"never repeat a previously used question" ledger** → our `question_usage` table. |
| [`TheFierroS/askesis`](https://github.com/TheFierroS/askesis) | MIT | AI pipeline shape: extract → chunk → retrieve → **generate → judge with a different model → dedupe against pool**. Blueprint for Phase-2 AI generation. |
| [`heshengtao/exameow`](https://github.com/heshengtao/exameow) | Apache-2.0 | XLSX import/export with **smart column mapping** → our importer UX. |
| `Niraj-Kamdar/...`, `pedroufv/exam` | MIT | Standard bank→paper→attempt REST surface. Nothing novel; we beat them on pattern/SLO modelling. |

---

## 5. Technical constraints discovered while auditing (they shape the design)

| Finding | Evidence | Consequence |
|---|---|---|
| **English board PDFs extract cleanly** | `pdftotext -layout` on the 15.76 MB BIEK bundle → 4,566 lines, 30 subject papers, section/marks markers intact (`docs/evidence/biek_extracted_text.txt`) | The PDF-extraction pipeline is viable for English. |
| **Urdu PDFs extract as garbage** | The Urdu pages of the same official PDF came out as mojibake (` …`) — Nastaliq PDFs embed subsetted fonts with broken `ToUnicode` CMaps | **Never promise automated Urdu PDF extraction without OCR.** Mitigation verified: `tesseract-ocr-urd` installs successfully in this environment → OCR fallback path exists. |
| **WeasyPrint + Pango renders Nastaliq correctly** | `docs/evidence/pdf-render-probe.pdf` / `.png` (Urdu shaped + RTL, watermark, OMR bubbles, `v²=u²+2as`, √2, ½mv², footer page numbers) | PDF engine decided: **WeasyPrint**, not ReportLab. |
| **robots.txt is not a licence** | Several sites permit crawling while their terms forbid reproduction (and PCTB forbids it in print) | Verdicts above consider robots **and** copyright **and** commercial fairness, not robots alone. |

---

## 6. Final seed-bank plan (how we honestly reach "500+ questions")

> **⚠️ SUPERSEDED — see [`docs/03-seed-content-strategy-FINAL.md`](docs/03-seed-content-strategy-FINAL.md).** The tiering below was **accepted** by the user and then hardened into a full legal position + risk register + code-level enforcement. The FINAL document adds: the CC-BY-4.0 packaging-vs-content limitation, the Copyright Ordinance 1962 s.57(1)(h) analysis, a 13-entry risk register, and the `visible_to()` query gate. Treat the FINAL document as authoritative.

| Tier | Content | Volume | Licence / basis | Default state |
|---|---|---|---|---|
| **A** | UrduMMLU rows from **official boards** (FBISE, BISE Multan) — Urdu MCQs, Class 9–12, board+year tagged | **1,691** | CC-BY-4.0 + public exam documents, attributed | ✅ Seeded in `seed_data.json` |
| **B** | Remaining UrduMMLU rows (third-party sites) | 25,282 | CC-BY-4.0 compilation; upstream authorship disclosed | 🅱️ Stage in `questions` with `status='quarantined'`, `/admin/sources` toggle |
| **C** | **Authored** Short & Long questions answering the gap no dataset fills — Class 9–10 Physics, Chemistry, Biology, Mathematics, English | **~200 (target)** | Original work, `source_type='authored'`, `license='original'` | ✅ Seeded |
| **D** | Teacher/CSV/XLSX import — the real volume path for any school | unlimited | Customer's own content | ✅ Importer built in MVP |
| **E** | AI generation from a chapter PDF the user uploads | unlimited | User-supplied input, provider-agnostic | ⏭️ Phase 2 |

**Total shipped seed:** ~1,891 questions, comfortably past the 500 target, **all legally attributable** — and the architecture is identical for 26k because the loader is the same code path.

**Attribution we will display:** `Source: MBZUAI/UrduMMLU (CC-BY-4.0) · Original: BISE Multan 2025` — rendered on the question card in the bank, in the admin source panel, and in `DATA_SOURCES.md`.

---

## 7. Scraper / ingestion modules (compliance built into the base class)

```
/scrapers
  ├── base_scraper.py       # robots.txt fetch + parse + cache, Content-Signal gate,
  │                         # 1 req/2s throttle, honest UA, retry/backoff, run log
  ├── robots_audit.py       # regenerates the table above on demand (CI-friendly)
  ├── pctb_pdf_extractor.py # ⚠️ DISABLED by default — emits a copyright warning and
  │                         #     exits unless an admin explicitly enables it for
  │                         #     content they are licensed to use
  ├── board_pdf_extractor.py# permitted boards only (BIEK /ModelPaper/ etc.);
  │                         # pdftotext → pattern facts; OCR branch for Urdu
  ├── dataset_loader.py     # UrduMMLU / INCLUDE / SciQ → normalised Question rows
  ├── pairing_scheme_parser.py # facts-only extraction: chapter→MCQ quotas, pairings
  └── deduplicator.py       # rapidfuzz + normalised-text hashing across all sources
```

`base_scraper.py` refuses to run against any host whose `robots.txt` disallows the path, or whose `Content-Signal: ai-train=no` / `search=no` says otherwise — the check is code, not documentation.

---

## 8. Re-audit procedure (keep this file honest)

1. Run `python3 scrapers/robots_audit.py` — it re-fetches every domain's `robots.txt`, records HTTP status, directives and any `Content-Signal` lines, and rewrites §1–§3 of this document's source table.
2. For any dataset in §4, re-read the licence field via the Hugging Face API:
   `curl -s https://huggingface.co/api/datasets/{org}/{name} | jq '{id, gated, tags}'`
3. Recompute the seed slice SHA-256 and compare with `seed_data/tier_a_seed.json.sha256_of_slice`. **A mismatch means the upstream dataset changed** and the provenance record is stale.
4. Update the **Last audited** date at the top and note what changed.

**Audit log**

| Date | Auditor | Change |
|---|---|---|
| 2026-10-07 | agent (build sandbox) | Initial audit — 13 domains fetched, UrduMMLU verified and profiled, PCTB restriction identified, BIEK extraction tested |
| 2026-10-07 | agent (Slice 1) | Tier A slice (50 rows) built and hashed; seed committed with attribution |

---

## 9. Statement of limitations (read before relying on any row above)

- **`robots.txt` is not a licence.** Several sites permit crawling while their terms forbid reproduction. Every verdict above weighs robots directives, expressed copyright terms, and commercial fairness — not robots alone.
- **Absence of a restriction is not permission.** Where a site expresses no policy (`biselahore.com`), we take **facts** (marks distributions, chapter pairings) and cite the source. We do not mirror documents.
- **Licence fields on datasets are self-declared.** We record what the publisher states and cite it; we cannot independently verify a publisher holds rights in every constituent work. Hence the tiering and the risk register.
- **This file is not legal advice.**


---

## 10. Pattern-verification sources (added Slice 1.5)

These sources were consulted **to verify exam structure only** — no question text was ingested into the
bank from any of them. They are recorded here because the pattern rows carry `source_url` and a
verification tier the teacher can audit.

### 10.1 Primary source — `verified · official PDF` tier

| Source | URL | What it established | Archived copy |
|---|---|---|---|
| BISE Attock — Table of Specification, Physics 9 | `https://www.biseatd.edu.pk/images/subject-category-subjects/Model_Paper/Physics/TOS_physics_9.pdf` | Table 1: MCQs 12/12 @1; RRQs 8/11 @4; ERQs 3/4 @7; **Total 65**. Also the per-chapter MCQ split and chapter weightage (%) | `data/raw/biseatd/TOS_physics_9.pdf` + `docs/evidence/official-patterns/` |
| BISE Attock — Model paper, Physics 9 | `.../Physics/model_paper_physics.pdf` | Confirms the printed instruction wording: Section A *Marks 12*; Section B *Marks 32*, "attempt any eight, each carry 4 marks", 11 items printed; Section C *Marks 21*, "attempt any three, each carry 7 marks", 4 items printed | `data/raw/biseatd/model_paper_physics.pdf` |
| BISE Attock — Marking scheme / rubrics, Physics 9 | `.../Physics/marking_schemes.pdf` | Confirms 4 marks per Section B item (e.g. 1+1+2) and cites the Punjab Textbook Board (KPTBB) chapter references | `data/raw/biseatd/marking_schemes.pdf` |

**robots.txt audit:** `https://www.biseatd.edu.pk/robots.txt` returns **HTTP 404** — no robots file, no
crawl restrictions declared. Documents were fetched one at a time with an identifying user-agent, at a
rate of three requests total. `biselahore.com` (audited in Phase 2) imposes no restriction on
`/downloads/` but its model-paper PDF returned **404** at audit time; the Wayback Machine holds **no**
snapshot of it.

### 10.2 Secondary sources — `verified · 5 secondary sources` tier

| Source | URL | Claim |
|---|---|---|
| TaleemWeb | `taleemweb.com/9th-class-physics-pairing-scheme/` | 12 MCQ + 30 short (5 of 8 in each of three sections) + 18 long (2 of 3) = **60** |
| Maryam Ko Batayn | `maryamkobatayn.pk/9th-class-physics-paper-scheme/` | same 60 split; per-chapter MCQ table |
| Hira Academy | `hiraacademy.com.pk/class9-physics-pairing-scheme.html` | same 60 split for the 2027 new syllabus |
| freebooks.pk | `freebooks.pk/pairing-schemes/.../class-9-physics-pairing-scheme-2026-pdf-download-punjab-boards/` | same split + 75% knowledge / 25% analytical |
| Zahid Notes | `zahidenotes.com/2019/12/9th-class-physics-new-pairing-scheme.html` | same split; MCQ chapter table identical to the official TOS |

### 10.3 Statement of limitation for pattern data

Board schemes are revised annually and the boards themselves circulate more than one structure at the
same time (an SLO/assessment-framework model paper alongside an annual-scheme pairing scheme). Every
pattern row therefore carries a **status tier** plus a **`verification_note` displayed to the teacher in
the pattern picker**, and the generated PDF prints the pattern name and status on the cover. A pattern is
never presented to a teacher without the reason to trust it — or the reason not to.

---

## 11. Licence registry reconciliation — `backend/seed_data/sources.json` (Slice 3)

`backend/seed_data/sources.json` is now the **machine-readable** form of the licence facts in
this document: name, licence, licence URL, required attribution text, statement of limitation,
tier, and the sources we deliberately **exclude** with the reason. It is read by
`app/licensing.py`, which merges those facts with **live question counts from the database**,
and serves them to `GET /api/licenses` (public, unauthenticated) and
`GET /api/admin/sources` (the SchoolAdmin's view). One builder, two audiences, so the two
pages cannot drift.

Counts below are **live from the database**, not hand-maintained — they move as the bank grows.

| Registry key | Name | Licence | Tier | Questions held (live) |
|---|---|---|---|---|
| `urdummlu` | MBZUAI/UrduMMLU (HuggingFace) | CC-BY-4.0 | A+B | the wrapper count: every row with an upstream source (**63**) |
| `fbise` | FBISE (Federal Board past papers) | Publicly released board papers | A | Tier A rows name FBISE as the examination source; the row is held under the UrduMMLU wrapper |
| `ustad360` | Ustad 360 | No licence granted to us — third-party, not board-verified | B | **12, all quarantined** until a school accepts the Tier B disclaimer |
| `mcqtimes` | MCQ Times | third-party, not board-verified | B | 0 held (candidate pool) |
| `testpoint` | TestPoint PK | third-party, not board-verified | B | 0 held (candidate pool) |
| `etest` | eTest | third-party, not board-verified | B | 0 held (candidate pool) |
| `examaunty` | ExamAunty | third-party, not board-verified | B | 0 held (candidate pool) |
| `gotest` | GoTest | third-party, not board-verified | B | 0 held (candidate pool) |
| `pakmcqs` | PakMCQs | third-party, not board-verified | B | 0 held (candidate pool) |
| `biseatd` | BISE Attock (pattern verification only) | Reference-only — no question text ingested | reference | 0 — pattern metadata only |

**Why only Ustad 360 has Tier B rows:** the Tier B slice is filtered to Physics 9, and a
round-robin across all seven upstream sites returned 12/12 Ustad 360 rows — it is the only one
of the seven with Physics 9 items in the UrduMMLU source field. That is a fact about the
dataset, not a preference for that site: the other six remain registered as candidate pools and
will fill as more subjects are added.

**Excluded, with reason** (published on `/licenses` so the decision is auditable):

| Key | Name | Reason |
|---|---|---|
| `pctb` | PCTB (Punjab Curriculum and Textbook Board) | Site notice restricts content to "viewing purposes / personal use only"; the imprint forbids preparing test papers. **Hard blocker — never ingested.** |
| `model-paper.com` | model-paper.com | Belongs to the **PSEB (Punjab School Education Board, Mohali, India)** — a different jurisdiction's board. Never cite as a Punjab (Pakistan) source. |

### 11.1 Teacher-imported content

Rows a school uploads (`POST /api/questions/import`) are **not** third-party sources and do
not appear in this registry. They are stored with `source_type='teacher_imported'`, a
`school_id`, and the six mandatory provenance fields pointing at the school itself
(`source_dataset='Teacher import — <school>'`, `license='School-owned upload'`,
`attribution_text='Imported by user:<id> for <school> on <date>'`). They are visible **only**
to the uploading school, they are badged `[Teacher-imported · <school>]` in the UI and the
PDF, and they are excluded from every licence count above. The importing school is the user
of record for its own uploads — the s.57(1)(h) distinction in §1.4 of
`docs/03-seed-content-strategy-FINAL.md` applies here, and we never pre-load PCTB content on
a school's behalf.

### 11.2 Re-audit checklist for this section

1. `GET /api/licenses` returns every row in the table above, each with a `license_url` and an
   `attribution_text` (test-gated: `test_slice3_import.py::test_licenses_endpoint_is_public_and_complete`).
2. `license_url` resolves (CC-BY-4.0 links to `creativecommons.org`).
3. `question_count` matches `SELECT COUNT(*) FROM questions WHERE upstream_source_name = ...`.
4. Any new ingestion path adds its registry entry **before** the first row lands.
5. **Any new export format** consumes `backend/app/export/obligations.py` rather than
   restating the duties, and ships a test asserting the dataset name, the licence, the
   footer attribution string and the `/licenses` link survive in it. Slice 5 added DOCX and
   QTI 2.1 this way; `backend/tests/test_slice5_export.py` is the pattern to copy.
6. **A new provenance case is a new obligation, not just a new badge.** Slice 6's
   AI-generated rows owe no attribution — and that silence would let a paper of model
   output read as a teacher's own work, so the duty inverted: the paper must state that
   some items are AI-generated and are *not* board questions. §11.3 records the case.
   When adding a fifth case, ask what the artefact would *imply* if it said nothing.


---

### 11.3 AI-generated content (Slice 6)

| Field | Value |
|---|---|
| Source | The school's **own supplied chapter text**, plus the model named on the run row |
| Licence | `School-owned original (AI-assisted)` — no third-party rights are involved |
| Attribution owed | **None.** No third-party content is reproduced |
| Obligation instead | **Do not let it pass as board or human-authored work** |
| Where it appears | Footer clause on every page; a full paragraph on the About page; a permanent `[AI-generated]` badge on the item |
| Record kept | `ai_generations` — provider, model, judge model, source kind, topic, requested / produced / kept / rejected counts, and the reason for every rejection |
| Retention of source | The uploaded PDF is read into memory, converted to text and dropped. Only a 400-character preview of the passage *used* is kept, to audit what the model saw |

**Nothing here changes the Tier A or Tier B position.** A paper can now carry four kinds of
item at once — board-sourced (Tier A), third-party (Tier B), school-authored, and
AI-generated — and the About page accounts for each in its own terms. Attribution is owed
for the first two; disclosure is owed for the last.

## 12. Expansion-brief source clearance (checked 2026-10-10)

Checked before the data-expansion turn. **Terms and robots only; no page content was fetched.**
Rule applied (owner, 2026-10-10): a non-owner-cleared site is cleared only if `robots.txt` allows
AND its terms do not forbid automated access. A source with no retrievable terms is **manual reference only**.
Blocked regardless: PCTB (`pctb.punjab.gov.pk`, all rights reserved) and any commercial question bank.

### 12.1 Owner-cleared (fetch allowed for publicly released board papers only)

| Source | robots.txt verdict | Terms | Verdict |
|---|---|---|---|
| BIEK — `biek.edu.pk` | Blanket allow; disallows `/images`, `/css`, `/database`, `/datesheet`, `/Results-2020`, `/cgi-bin`, `/BIEK_Admin`, `/aspnet_client` | not checked (owner-cleared) | **Cleared** — honour those disallow paths |
| BISE Lahore — `biselahore.com` | No Disallow rules. Header carries a content-signal block with **no yes/no values set**, so it expresses no restriction. The header does cite EU Directive 2019/790 Art. 4 TDM reservations. | not checked (owner-cleared) | **Cleared** — owner to note the Art. 4 header |
| BISE Multan — `bisemultan.edu.pk` (redirects to `web.bisemultan.edu.pk`) | **Not retrieved** (fetch error). Homepage loads. | not checked (owner-cleared) | **Cleared, pending robots re-fetch** before any fetch |
| FBISE — `fbise.edu.pk` | `robots.txt` returns 404 (no restrictions stated) | not checked (owner-cleared) | **Cleared** |
| BISE Attock — `biseattock.edu.pk` | **Not retrieved** (fetch error) | not checked (owner-cleared) | **Cleared, pending robots re-fetch** before any fetch. Distinct from `biseatd.edu.pk` in section 0 |
| Wayback Machine snapshots of the above | not checked | not checked | **Cleared** (owner) |

### 12.2 Requires check: result

| Source | robots.txt verdict | Terms verdict | Verdict |
|---|---|---|---|
| **Taleem360** — `taleem360.com` | Allows all except `/admin/ /api/ /download/ /bookstorage/`; explicitly welcomes AI bots | **§8 prohibits "data mining, scraping, harvesting, or any automated extraction"**. §5 says community-contributed content "remains the property of its respective owners". | **Manual reference only — no automated fetch.** Robots allows, but the ToS forbids automated extraction. The brief also excludes Taleem360 proprietary notes. |
| **Ilmkidunya** — `ilmkidunya.com` | Allows all; disallows `/*?q=*`, `/admin/`, `/login/`, `/tag/` and similar | **Not located** (`/terms`, `/terms-and-conditions.aspx` return 404). Homepage footer: "All rights reserved". | **Manual reference only** — no ToS found; site content declared all-rights-reserved |
| **PakBoards** — `pakboards.com` | Allows all except `/api/*`, `/internal/*`, `/account`, `/admin/*`. Its sitemap line points to `localhost:3000` (misconfigured, harmless). | **Terms §Acceptable Use prohibits "bots, scrapers … to … extract, or download content … in bulk without prior written permission."** Past papers "may be subject to copyright held by the respective boards". | **Manual reference only — no automated fetch** |
| **Zahid Notes** — `zahidenotes.com` | Disallows `/wp-admin/` only | **Not located** (`/p/terms-and-conditions.html` and `/p/disclaimer.html` 404; footer links are placeholders). Content is third-party coaching notes. | **Manual reference only** — no ToS found; notes are excluded by the brief in any case |
| **AlQalam Coaching Center** — `alqalamcoachingcenter.com` | Disallows `/wp-admin/` only | `/terms-of-use-html/`: no automated-access clause and no copyright grant; Pakistan law | **Rule-4 result: cleared, scope-limited.** Use only for publicly released exam papers. Its coaching notes are third-party copyrighted material, which the brief excludes. **Owner to confirm.** |
| **Rashid Notes** — `rashidnotes.com` | **Not retrieved** (both `www` and apex fail) | **Not located**; homepage fetch failed | **Manual reference only** — cannot verify |
| **Hira Science Academy** — `hiraacademy.com.pk` | Allows all; sitemap only | §1 forbids "reproducing, redistributing, … or modifying our original content without prior written consent". §3 flags hosted third-party files as "requiring review". The ToS does not name automated access. | **Manual reference only.** The ToS bars reproduction of its original notes. Ingesting by scrape is reproduction. **Judgment call, owner to confirm.** |

### 12.3 Consequences for the expansion turn

- **Automated fetch allowed:** the owner-cleared BISE/FBISE/Wayback sources (12.1), and AlQalam for public exam papers only.
- **Manual reference only:** Taleem360, Ilmkidunya, PakBoards, Zahid Notes, Rashid Notes, Hira Academy. A human may read them to author original questions. Nothing is copied or ingested from them.
- **Open items for the owner:** (1) confirm the AlQalam scope; (2) confirm Hira is manual-only; (3) note the `biselahore.com` Art. 4 header; (4) re-fetch `robots.txt` for `web.bisemultan.edu.pk` and `biseattock.edu.pk` before any fetch.

### 12.4 Narrow Drive clearance and BISE Attock drop (MEGA-TURN #5, 2026-10-10)

- **`drive.google.com` — narrow clearance (owner, 2026-10-10).** Cleared only for direct file URLs found on `bisemultan.edu.pk` listing pages, and on the same terms for model papers linked from the board's own listing pages. No Drive crawling, no Drive search, no folder listing, no authentication. Auth-walled, 404 and non-paper files are skipped. Each fetched URL is recorded in §14. Stop rule: more than 20% of Drive links failing means STOP and report.
- **Owner decision on the 36 Drive 404s (2026-10-10):** accept the 141 fetched files and do not retry the 36 HTTP 404 links.
- **BISE Attock — dropped after one retry (owner, 2026-10-10).** Log text: "BISE Attock — domain unreachable, excluded from Phase B". Checks: `biseattock.edu.pk/robots.txt` and `www.biseattock.edu.pk/robots.txt` (no response); Wayback 2025 snapshot (HTTP 404, no archive). The domain stays out of scope for this turn. No robots text was read, so none is assumed.

## 13. MEGA-TURN #5 Phase 0 — source re-checks (2026-10-10)

- **BISE Multan, 0.1 (re-fetched).** `web.bisemultan.edu.pk/robots.txt` returns 200. Its only rule is `Disallow: /wp-admin/`. `bisemultan.edu.pk` redirects to the web host.
- **BISE Multan, past-paper pages.** The `/past-papers-9th/`, `/past-papers-10th/` and `/question-papers-*` pages list per-exam sets. **Every subject PDF on those pages is hosted on Google Drive** (`drive.google.com/file/...`). `drive.google.com` is **not** on the owner's cleared list, so none of those files has been fetched. Clearing it is a separate decision.
- **BISE Attock, 0.1 (not re-fetched).** `biseattock.edu.pk` and `www.biseattock.edu.pk` fail to connect (no response) from the sandbox, for http and https. Robots cannot be read, so the domain stays **not cleared for fetch** until the robots file can be read.
- **FBISE.** `fbise.edu.pk` returns **HTTP 403** to automated requests. I did not try to get around the block. The domain stays uncleared for scraping until it allows access.
- **BIEK.** On-domain PDFs are model papers, scheme documents and forms. They are not past papers, so they are **out of scope** under the owner's "past papers only" rule.
- **BISE Lahore.** The on-domain pages list tenders, notifications and result portals. I found no past-paper listing.
- **AlQalam, 0.2.** Owner-confirmed in MEGA-TURN #5: **exam papers only**. Coaching notes stay excluded.
- **UrduMMLU Tier B.** The 25,282 rows from third-party sites (Ustad 360, MCQ Times, TestPoint, eTest, ExamAunty, GoTest, PakMCQs) are **not** ingested in this turn. Ingesting them conflicts with the standing rule against third-party proprietary text. See the Phase A report.

## 14. MEGA-TURN #5 Phase B — past and model papers fetched (2026-10-10)

**Clearance used.** `drive.google.com` (narrow: BISE Multan past papers only). Only Drive file links found on `web.bisemultan.edu.pk` listing or per-exam pages were fetched, via the direct-download pattern (`/uc?export=download&id=…`). No folder crawling, no Drive search, no authentication. Rate limit 1 request per 2 s per host. robots.txt checked per host (BISE Multan allows all except `/wp-admin/`; BIEK disallows only admin, CGI and asset paths; `/ModelPaper/` is not disallowed).

| Source | Scope | Result |
|---|---|---|
| `web.bisemultan.edu.pk` (direct PDFs on-domain) | past papers, legal text | 3 direct PDFs fetched. All 3 are BISE Act / Rules / Regulations, **excluded** (not papers). |
| `drive.google.com` (narrow) | BISE Multan per-exam pages | Crawl stopped at the owner's 20% failure rule. **177** distinct Drive file IDs found on crawled pages. **141 fetched**, **36 skipped** (all HTTP 404: deleted or unshared). Failure rate 20.3%, so the run stopped. Pages not yet crawled were not visited. |
| `biek.edu.pk` | `ModelPaper/` PDFs (model papers) | **3 fetched** (ModelPAPER2017; Model Paper 2026; SCI GENERAL Mathematics-II model paper 2026). Scheme and forms documents not fetched. |
| `fbise.edu.pk` | — | Not fetched (403 to automated requests). Not circumvented. |
| `biseattock.edu.pk` | — | Not fetched (unreachable). |
| `www.biselahore.com` | — | No past-paper listings on-domain. Nothing fetched. |

**Totals in `data/raw/past_papers/` (content-addressed by sha256):** 147 files, 387.9 MiB (406.8 MB). Measured 2026-10-10 with `du -sb`; the earlier "389 MB" figure was not measured and is withdrawn. **3 excluded** (BISE Act / Rules / Regulations, legal text), **144 candidate papers** (141 BISE Multan Drive papers, 3 BIEK model papers). Index: `data/raw/past_papers_index.json`. Manifest: `data/raw/past_papers_manifest.jsonl`. Fetcher: `scripts/fetch_past_papers.py`.

**Content check.** **142 of the 144 candidate papers have no usable text layer.** They are scanned or CamScanner images, so PyMuPDF text extraction returns nothing for them. Only 2 candidate papers have a text layer. The 3 legal documents also have one. OCR is required for the rest.

**Known gaps.** The 2025/2026 9th-class sets are titled `question-papers-with-key`. The "with key" wording was not checked, so they may contain embedded answers. Classes are detected from the URL and anchor text. 6 files have no class or subject.

## 14a. MEGA-TURN #5 Phase B addendum — OCR, legal exclusions, extraction (2026-10-10, later)

- **Excluded from the library and from extraction:** three BISE Act, Rules and Regulations PDFs fetched from the board site. They are legal texts, not question papers. Excluded by name in `scripts/build_pdf_library.py` and `scripts/extract_past_papers.py`.
- **Searchable documents:** 144 (141 BISE Multan Drive files, 3 BIEK model papers). The 36 HTTP 404 Drive links were not retried (owner decision).
- **OCR run:** Tesseract 5.5.0 (`urd` + `eng`), 200 dpi, PSM 6, per-word confidence. 1,021 pages: 941 OCR, 80 text layer. Gate: mean word confidence ≥ 60 → searchable; below → `text_unavailable` (not indexed). 731 pages searchable, 290 unavailable. Stats in `docs/evidence/ocr/ocr_stats.json`.
- **Source of each fetched URL:** unchanged, recorded in §14 above.
- **Terms for the OCR output:** the OCR text is internal search and extraction data. The library shows the original PDF, not OCR text. Search results link to the board's publicly released file.

## 15. MEGA-TURN #5 — Phases C to G: what each source now contributes (2026-10-10)

| Source | Clearance | Rows / documents in the workspace | Status |
|---|---|---|---|
| UrduMMLU (`MBZUAI/UrduMMLU`, CC-BY-4.0) | Cleared (HF, CC-BY-4.0) | 1,460 Tier A rows: 50 approved (dataset), 1,410 draft | Drafts await review (R-53: no global reviewer). Chapter 0 (D-18). |
| BISE Multan past papers (`bisemultan.edu.pk` + Drive file links) | Cleared: board site; narrow Drive clearance (owner, 2026-10-10) | 141 PDFs fetched and indexed; 21 drafts from 10 class 9 papers (offline provider) | Drafts await review. No real extraction run yet. |
| BIEK model papers (`biek.edu.pk`) | Cleared (owner, 2026-10-10) | 3 PDFs indexed as `model_paper`. Class per paper from the header: **none identified, all 3 unassigned** (see §16). 0 drafts stored. | Unassigned. Output unproven (R-62). |
| BISE Attock | Cleared, then **dropped** after one retry (owner rule) | 0 | Excluded. |
| BISE legal texts (Act, Rules, Regulations) | Not question papers | 3 | Excluded from library and extraction. |
| Tier B, third-party MCQ sites | Excluded by owner (2026-10-10). **Never fetched.** | 12 quarantined rows (upstream Ustad 360) held from earlier work | Held, not in the bank. Attribution overlap with UrduMMLU (R-59). |
| Ustad 360, professional-studies rows | Excluded by owner (confirmed 2026-10-10) | Ustad 360: the 12 quarantined rows above. Professional-studies: not ingested | — |
| PCTB (`pctb.punjab.gov.pk`) | Blocked (all rights reserved) | 0 | Not fetched. |

**Database state (scratch copy `backend/expansion/phase_b_validation.db`; `dev.db` unchanged, head 0012):**
approved 137 (class 9), drafts 1,431 (1,410 UrduMMLU + 21 past paper), quarantined 12, and 481 UrduMMLU drafts in class 10.
PDF library: 147 document rows (144 searchable, 3 excluded), 731 searchable pages, 290 unavailable.

**Re-verification:** `docs/evidence/pdf_library/search_samples.json` (search); `docs/evidence/past_paper_sample/summary.json` (extraction validation);
`docs/evidence/model_paper_sample/summary.json` (model paper); `docs/evidence/past_paper_sample_dryrun_all/summary.json` (dry run, 102 selectable, 42 skipped).

## 16. MEGA-TURN #5 — BIEK model papers: class per paper from the header (R-59 owner binding, 2026-10-10)

**Rule (owner, binding).** "Part I" in the header → class 11. "Part II" → class 12. No part label → **unassigned**. The class is read from each paper's own header. Nothing is guessed. An unassigned draft stays `draft`, carries a `source_note`, lands in the platform queue with a flag, and cannot be approved until a class is set (HTTP 400).

**Result: none of the three papers has a "Part I" or "Part II" label, so all three are unassigned.** Each header was read from the PDF text layer or, where that is empty, from OCR (`data/ocr/pages/<sha8>.json`).

| File (sha8) | Pages | Title as printed | Part label found | Class | Subject | Dry run (2026-10-10) |
|---|---|---|---|---|---|---|
| `c0930349.pdf` | 82 | "Board of Intermediate Education, Karachi — HSC Annual Examinations 2026", a booklet of subject papers (the OCR index lists Botany, Chemistry, Mathematics, Computer Science and others) | "Paper-I" / "Paper-II" labels per subject (OCR of the cover is partly unreadable). No "Part" | **unassigned** | Multi-subject, not identified | **Skipped: subject not identified** |
| `a3cd2a04.pdf` | 4 | Single-subject Mathematics paper, 2026 (file name: "SCI GENERAL Mathematics-II NEW BOOK MODEL PAPER 2026"). Page text has no title line. | None in the text. "Mathematics-II" appears only in the file name, and a file name is not a header | **unassigned** | Mathematics | **Selected as unassigned** (class 0, school_id NULL, note set). Offline provider produced 0 drafts |
| `908560bd.pdf` | 74 | Board of Intermediate Education, Karachi circular (dated 2016; the reference number is not legible in the OCR), "Model Question Papers for HSC PART-I & PART-II Annual Examinations 2017" | Covers **both** parts in one document | **unassigned** (a document covering both parts has no single class) | Multi-subject, not identified | **Skipped: subject not identified** |

**Correction to the earlier dry run.** My notes said c0930349 and a3cd2a04 were skipped for "class not identified". The saved evidence (`backend/expansion/biek_dryrun/summary.json`, 14:16) shows c0930349 as "subject not identified", a3cd2a04 as "class not identified", and 908560bd as "subject not identified". The corrected reasons are the ones above.

**Earlier validation run used an operator class.** The model-paper validation run (`docs/evidence/model_paper_sample/`) passed `--class-level 11` for a3cd2a04. That broke the rule that class comes from the header alone. It produced 0 drafts, so no stored row carries class 11. It is logged as a deviation in `docs/MEGA_TURN_5_REPORT.md`.

**Code.** `scripts/extract_past_papers.py` now selects a paper with no class in its header as an unassigned paper: `class_level = 0` (`UNASSIGNED_CLASS`, a sentinel because `Question.class_level` is NOT NULL), `school_id = None` (platform content), `source_note = "Class level unknown — assign before approval."`. Subject detection is unchanged, so a multi-subject booklet is still skipped. Tests: `backend/tests/test_extract_unassigned.py` (4 selection tests and 1 write-path test).

**Library.** The three PDFs are in `data/raw/model_papers/` (copies, verified by sha256 against `pdf_files`). Their `pdf_files.class_level` stays NULL, which is the honest value for an unassigned paper. The pdf_files table is nullable.

**What is needed to move these forward (owner decisions, not made here):**
1. `c0930349` and `908560bd` are multi-subject. Either split them by subject before extraction, or drop them. Their classes are unassigned either way, under the header rule.
2. `a3cd2a04` (Mathematics) needs an AI provider key to yield items. The offline extractor produced none from it, with `mcq` or `short` items.
3. No BIEK paper has a Part label in its header, so no class can be assigned from the header. Any class would need the owner's explicit instruction, per paper.

## 17. MEGA-TURN #6 — Parts E and F checks (2026-10-10)

Read-only checks. Nothing was ingested or scraped in this section.

| Source | Check | Result | Decision |
|---|---|---|---|
| PCTB (`pctb.punjab.gov.pk`) | robots.txt and E-Books | Timed out. Terms reserve all rights (§12). | Blocked (R-67). |
| Sabaq (`sabaq.pk`) | robots.txt | Allows general crawling. Disallows `/src/`, `/cache/`, `/composer/`, `/config/`. Sitemap listed. | Terms still unverified. Not scraped. |
| HF `Abdullah08/Urdu-MCQ-Exam` | API and README | MIT. No data files. | Not ingested. |
| HF `abdullah693/adaption-urdu-edu-cultural-reasoning` | API and sample | CC-BY-SA-4.0. Mixed domain, 39,913 rows, derived from UrduMMLU. No grade labels. | Not ingested (R-71). |
| HF `openai/gsm8k` | API and README | MIT. English grade-school math word problems. No grade labels. | Not ingested (R-71). |
| HF `dim/grade_school_math_instructions_3k` | README | MIT. 3,000 rows. | Not ingested (R-71). |
| Kaggle (search only) | search snippets | Urdu LLM benchmark (CC BY 4.0 and CC BY-SA 4.0 both listed). Adult-level. Not downloaded. | Not ingested. |
| FBISE (`fbise.edu.pk`) | robots and home | HTTP 403. | Not circumvented. Dropped for now (R-72). |
| BISE Faisalabad, Gujranwala, Sahiwal | robots and home | HTTP 403. | Not circumvented. Dropped for now. |
| BISE Rawalpindi, DG Khan | robots and home | Not resolvable (HTTP 000). | Not resolved. |
| BISE Sargodha | robots and home | robots 404. Home 200 (notices and tenders only so far). | Sharing-ban and listing checks incomplete. |
| BISE Bahawalpur | robots and home | robots 404. Home 200 (news only so far). | Sharing-ban and listing checks incomplete. |
| BISE Multan | robots | Redirects to `web.bisemultan.edu.pk`. | Owner decision (R-72). |
| BIEK | manifest | Two multi-subject booklets (`c0930349`, `908560bd`) tagged `dropped_multi_subject`. | Search only (A2). |

Evidence: `docs/evidence/mt5_part_f_robots_recon.txt`.

### 17a. MEGA-TURN #6 — owner decisions and follow-up checks

- **Sabaq (`sabaq.pk`) — dropped.** robots.txt allows general crawling, but the privacy page states "All rights reserved", and says videos may not be copied without written permission. No CC-BY, CC-BY-SA, MIT, Apache or public-domain licence is stated. Not scraped, not ingested.
- **Khan Academy — excluded.** Its content is CC BY-NC-SA. NC is not on the allowed list. Not ingested.
- **BISE Multan — resume checked, nothing outstanding.** The six listing pages hold 29 PDF or Drive links, all in the manifest. The 177 per-exam links were enumerated earlier (141 fetched, 36 HTTP 404). A 404 is not retried. No new fetch was made.
- **BISE Sargodha — no past-paper listing on the official home page.** Only notices, schedules and tenders are present, plus a Grade 11 model-paper item (out of scope). Not scraped.
- **BISE Bahawalpur — home page returned HTTP 500 on the second request.** The first chunk shows news only. Retry later. No listing confirmed. Not scraped.
- **PCTB permission letter drafted:** `docs/PCTB_PERMISSION_REQUEST.md` (owner to send).

## MEGA-TURN 6 (autonomous) open-licence sources, 2026-10-10

Every row below is a **draft** (`status='draft'`, `school_id NULL`) and nothing is approved. Migration `0019_mt6_auto_open_drafts` writes them. Built by `backend/expansion/mt6_auto/build_candidates.py`. Report: `backend/expansion/mt6_auto/build_report.json`.

### Ingested

| Source | Licence (per row) | Rows in dev.db | Notes |
|---|---|---|---|
| `PuristanLabs1/GSM8K_Urdu` (HF) | MIT | 6,222 | Urdu grade-school maths. Final answer from the last `<<expr=value>>` annotation (R-75). Grade range 1–8 in `tags` (B-1). `class_level 0`. |
| `abdullah693/adaption-urdu-edu-cultural-reasoning` (HF), MCQ rows only | Per upstream: MIT 1,212 (`cais/mmlu` 1,056, `tau/commonsense_qa` 156); Apache-2.0 225 (`deepmind/aqua_rat`); CC-BY-SA-4.0 275 (`allenai/ai2_arc`) | 1,712 | `mod_ad_quiz` (10) and `urdu_grammar` skipped. The adaptation itself is CC-BY-SA-4.0. Correct key from "درست/صحیح جواب (X)". 7,230 option rows. |
| `ahsanfarooqui/UQuAD---Urdu-Question-Answer-Dataset` (GitHub) | CC0-1.0 | 139 | Only the Q and A pairs are kept. The passage text is not stored (R-78). The file has 139 questions, the README says 499. |

Subjects are taken from dataset metadata (`source` and `domain`). None of the rows has a class in its metadata, so `class_level = 0` (unassigned) and the review queue holds them until a class is set (R-76).

### Skipped (licence or scope)

| Source | Reason |
|---|---|
| `C0de-N1nja/NSCT-Preparation` (MIT) | Graduate IT competency test (NSCT), not school curriculum. MCQ provenance unclear. |
| `hasnain7abbas/css-mpt-prep` (MIT) | CSS/FPSC exam prep. Its scraper instructions copy MCQs from third-party sites, so the content licence is unclear. |
| `nabeelDanish/Urdu-Q-A-System` (MIT) | Rule-based QA prototype on one passage. Not a question bank. |
| `sameearif/UQA`, `Ahtsham25/Test-Maker-By-Shami-Academy`, `hasnainnaeem/Quizify` | No licence file. Skipped (unclear). |
| `AceMed_AI`, `SindhAI/urdu-question-answering` | Not found on GitHub (404). |
| `large-traversaal/math500_urdu_final`, `azherali/UrduMathReasoning`, `azherali/UrduMath`, `nassimjp/UrduMath` (HF) | No licence text in README. Skipped (unclear). |
| `mariasaif20/Urdu_MultiHop_QA` (MIT), `DANI001/urdu_ds2300` (Apache-2.0), `irtizaab/Latin-Roman-Urdu-QnA` (MIT) | Not educational. |
| `Abdullah08/Urdu-MCQ-Exam` (MIT) | No data files. |
| `opendoc-pakistan/pakistan-education-statistics`, `Ehtisham1328/urdu-idioms` and similar | Statistics or instruction sets, not questions. |
| `openai/gsm8k` (English, MIT) | Not in the Phase 1 list. Deferred. |
| Internet Archive, `pakbooks-seed-*` (202 items, labelled CC-BY-SA-4.0) | Hosts official FBISE and PCTB textbooks, Cambridge papers and NAVTTC plans. The uploader label is not a grant (R-79). Excluded. |
| Internet Archive, other hits for "Pakistan past papers", "Punjab textbook", "FBISE", "Urdu MCQ", "Pakistan education", and an open-licence filter | No open-licence educational items found. Phase 3 downloaded nothing. Scan results: `docs/evidence/auto_mt6/ia_search.json`, `ia_open_license_search.json`. |
| `khanacademypakistan.org` | Owner-excluded (CC-BY-NC-SA). robots.txt fetched (200, allowed). Terms not read. |
| `sabaq.pk` | Owner-excluded (all rights reserved). robots.txt fetched (200, allowed). Terms not read. |
| `ustad360.com` | On the exclusion list (R-59). robots.txt fetched (200, allowed). Terms not read. |
| `schoolzi.com` | Terms grant viewing rights only, and take a licence over user uploads. Not open. |
| `taleem360.com` | Footer: "All Rights Reserved". Not open. |
| `smartparho.com` | Restrictive contributor terms, some files view-only. Not open. |
| `docsity.com` | robots.txt returns 403. Not worked around. |

### Board sites
No board website was requested in this run. Board-derived content was not migrated and no board content was fetched.

## MEGA-TURN 6 delta run, 2026-10-11 (no new ingests)

Re-checked for new open-licence sources. None eligible. Full detail: `docs/MEGA_TURN_6_AUTO_DELTA_REPORT.md`.

- **HF:** 15 unique datasets from the listed terms, all previously assessed. New: `nassimjp/adaption-urdu-edu-cultural-reasoning` (CC-BY-SA-4.0), a mirror of an ingested dataset. Eligible new stems: 0. Skipped as duplicate.
- **HF, other:** `Redgerd/roman-urdu-alpaca-qa-mix` and `Qasim522/Roman-Urdu-Parl-split` (Apache-2.0, not educational questions). `oddadmix/qaari-0.1-ocr-urdu-news-dataset-small` (MIT, OCR news text). `hassan7272/urdu-finance-qa`, `Safwanahmad619/adaption-urdu-agri-qa` (-v1), no licence.
- **GitHub:** new permissive hits are not question sources (German citizenship test, chatbot, CTF, dashboards). Skipped.
- **Internet Archive:** `3rd-year-solved-past-papers` (CC-BY-NC-SA, skipped as non-commercial). `dae-gen-311-islamiat-pakistan-studies-book-preview` (uploader public-domain label on a commercial preview, skipped). `10th-pakistan-study-model-paper-and-guess-papers-fbise` (uploader public-domain label on coaching-academy MCQ books, skipped). `pakbooks-seed-*` still excluded. `dli.pahar.*` not question sources.
- **Robots.txt:** unchanged for khanacademypakistan, sabaq, schoolzi, taleem360, ustad360 and smartparho (allowed for generic agents). docsity 403, not worked around.
