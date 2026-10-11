# Phase 1 — Research & Analysis Report
## "Rising Stars Pakistan" (RSP) clone & improvement — PTB paper generator

**Prepared:** 2026-10-07 · **Scope:** competitive teardown, board-pattern research, data model inputs, feasibility probe
**Status:** ⚠️ Complete. Coding is blocked pending your answers to the 4 questions at the end of `02-architecture-and-plan.md`.

### How to read the confidence markers in this report
| Marker | Meaning |
|---|---|
| ✅ **Verified** | Confirmed on the vendor's own site/store listing or an official board document |
| 🟡 **Multi-source** | Consistent across ≥2 independent prep sites; treat as reliable but editable data |
| 🟠 **Conflicting** | Sources disagree (usually old vs new syllabus). Seeded as **provisional**, flagged in UI for teacher verification |
| 🔵 **Inferred** | My analysis/judgement, not a published fact |

---

## 1. Rising Stars Pakistan — competitive teardown

### 1.1 Products in the RSP family ✅
| Product | Platform | Notes |
|---|---|---|
| **Paper Generator (web)** | `risingstarspakistan.com/paper-generator/` | Free tier + paid tiers, claims "board-pattern paper in 2 minutes" |
| **Paper Generator App (Android)** | Play Store `com.rsppapergeneratorapp` | Primary product; 33 MB, v1.0, "Paper Maker / Generator" |
| **Rising Stars Pakistan (Android)** | Play Store `com.rising_star_learning_center.pakistan` | Study materials: notes, textbooks, past papers, quizzes, "earn rewards" |
| **Study Notes hub** | `risingstarspakistan.com/Studying_Notes/` | Chapter-wise notes, "pairing scheme roadmaps", quizzes for 9–12 |

### 1.2 Feature inventory ✅ (from site + store listing)
- Class coverage: **9th–12th only** (Punjab + Federal). Notes hub references "ALP" (Accelerated Learning Programme) syllabus.
- Inputs: board → class → subject → chapters; **Auto (board-pattern) selection** *and* **Manual question selection**.
- Coverage modes ("general method to pick questions"): chapter-wise, half-syllabus, full-syllabus test.
- Output: "subjective and objective on separate pages", auto section headings, **OMR/bubble sheet**, custom headers, **watermark**, "print-ready PDF", **answer keys**.
- Branding: academy name + logo on paid plans.
- Distribution: web + Android APK sideload + Play Store.
- Admin/teacher accounts: **not mentioned anywhere** — it is a single-user generator, not a multi-tenant school platform. 🔵

### 1.3 Monetization model ✅
| Tier | Price | Key limits |
|---|---|---|
| Free | Rs. 0 (lifetime) | Manual selection only, no academy branding, **no auto board pattern**, basic PDF, "limited MCQ/Short questions" |
| Pay-as-you-go | Rs. 30/paper (listed from Rs. 100, 70% off; another CTA says Rs. 20) | Branding, latest ALP board pattern, answer key, HQ PDF |
| Standard | 6 months | Unlimited generation, auto pattern, answer keys, 9–12, priority support |

🔵 **Read:** the real product is the **board-pattern engine + branding + answer key**, gated behind a paywall. The question bank is the moat; the generator logic is thin.

### 1.4 Where RSP is weak (our openings) 🔵
1. **No multi-teacher / school tenancy** — no centre admin, no teacher accounts, no shared departmental bank.
2. **No SLO / Bloom's taxonomy tagging** — despite Punjab moving to SLO-based assessment (see §3.6).
3. **No past-paper provenance** — questions aren't tagged board+year, so teachers can't see "this was BISE Lahore 2023".
4. **Threadbare analytics** — no difficulty balance meter, no Bloom coverage chart, no reuse/duplication tracking.
5. **No collaborative editing, no version history.**
6. **Narrow board coverage** — Punjab + Federal; Sindh, KPK, AJK, Balochistan not covered.
7. **No DOCX / LMS export** (Moodle XML, QTI) — teachers cannot edit the paper afterwards.
8. **Urdu support is unclear** — papers appear English-first; genuine RTL Nastaliq typesetting is not claimed.
9. **Paywall friction** — per-paper credits frustrate high-volume academies; Rs. 30/paper × 40 tests/month adds up.
10. **Android-first, dated web UX** — offline + mobile matter, but the web experience is the growth surface.

---

## 2. Market map & feature comparison

| Capability | **RSP** | PaperBanao | PaperGenius.pk | Xpert7 TestGen | TestHub.pk | Pak Test Solutions | Shami Academy (OSS) |
|---|---|---|---|---|---|---|---|
| Classes | 9–12 | 1–12 | 9–12 | 1–12 + BA | 🔵 school | 🔵 school | 9–10 |
| Boards | Punjab, Federal | PTB, AFAQ SNC, Oxford SNC | PTB, FBISE, SNC, AKU, Cambridge | PTB, FBISE, AJK + | Punjab | Punjab | Punjab |
| Auto board pattern | ✅ (paid) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Manual pick | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| **Urdu Nastaliq RTL** | ❌/unclear | ❌ | ✅ (Jameel Noori; ✨ differentiator they market) | ✅ (dual medium) | ❌ | ✅ dual-medium | ✅ (Noto Nastaliq; 🇵🇰 UI) |
| **OMR bubble sheet** | ✅ | ❌ | ❌ | ✅ (3 layouts, watermarked) | ❌ | ❌ | ❌ |
| Answer key | ✅ paid | ✅ | ✅ | ✅ | 🔵 | 🔵 | ✅ |
| Watermark/branding | ✅ paid | 🔵 | ✅ (43 header designs) | ✅ | ❌ | 🔵 | ✅ (institute name) |
| Anti-cheating variants (A–Z paper sets) | ❌ | ❌ | ✅ (26 variants) | ❌ | ❌ | ❌ | ❌ |
| Multi-teacher accounts | ❌ | ❌ | ❌ | PSEB-registered co. | ❌ | ❌ | ❌ |
| Question usage analytics | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| LMS export (QTI/Moodle) | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Open source | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ (GitHub, Kotlin/Compose) |

**Sources:** RSP site/Play Store; paperbanao.app; papergenius.pk; xpert7.com; testhub.pk; paktestsolutions.com; github.com/Ahtsham25/Test-Maker-By-Shami-Academy.
🔵 **Takeaway:** the market is crowded on "make a paper", and *nobody* is competing on the teacher/school workflow (accounts, bank governance, analytics, LMS export). That is our wedge — RSP's feature set with a proper multi-tenant SaaS spine around it.

---

## 3. Board examination patterns (the data the generator runs on)

> 🟠 **Critical design consequence:** published patterns differ by year, board, syllabus version (old vs new SNC/PECTAA) and even by which prep site you read. Therefore **patterns must be data — not code**: a `board_patterns` + `pattern_sections` + `section_rules` JSON schema, editable in Admin, each row carrying `syllabus_year`, `status` (`provisional` / `verified`) and `source_url`. Nothing is hard-coded in the generation engine.

### 3.1 Punjab (BISE Lahore, Rawalpindi, Faisalabad, Sargodha, Gujranwala, Sahiwal, Multan, Bahawalpur, DG Khan) — Class 9 🟡

> ⚠️ **CORRECTION (2026-10-07, Slice 1.5 · R-12).** The Physics row below — 12 MCQ / 28 short marks / 25 long marks, i.e. **65 theory marks** — was compiled from mixed syllabus years and is **superseded**. For the **2026/27** papers the Punjab boards publish a **60-mark theory** paper: **12 MCQ @1 = 12**; short questions printed as three sub-questions **Q.2, Q.3, Q.4** of **8 parts each, "attempt any 5 of 8" @2 = 30**; long questions **Q.5, Q.6, Q.7** (one per chapter group, each paired theory + numerical), **attempt any 2 @9 = 18**. Practical 10 marks is assessed separately. Five independent 2026/27 schemes agree (`taleemweb.com`, `maryamkobatayn.pk`, `hiraacademy.com.pk`, `freebooks.pk`, `zahidenotes.com`). The `PB-BISE-C9-PHY` pattern row now carries this split with `status: "verified"`. The official BISE Lahore model-paper PDF was a 404 at audit time, so the remaining task is to re-check against that PDF when it returns — see `RISK_REGISTER.md` R-12 and README §6.1. Treat **every other subject row below as still unverified.**
| Subject | Total | MCQ | Short Q | Long Q | Practical |
|---|---|---|---|---|---|
| Mathematics | 75 | 15 | 36 | 24 | — |
| Physics | 75 | 12 | 28 | 25 | 10 (65 theory) |
| Chemistry | 75 | 12 | 28 | 25 | 10 (65 theory) |
| Biology | 75 | 12 | 24 | 24 | 15 (60 theory) |
| Computer Science | 60 | 10 | 20 | 20 | 10 (50 theory) |
| English | 75 | 19 | see §3.4 (structured) | see §3.4 | — |
| Urdu | 75 | 15 | 30 | 30 | — |
| Islamiat | 50 | 10 | 20 | 20 | — |
| Pak Studies | 50 | 10 | 24 | 16 | — |
| Tarjuma-tul-Quran | 50 | 10 🟠 | 25 🟠 | 10 🟠 | — |
| Optional (Economics, Education, History of Pakistan, Geography, Civics) | 50 | 10 | 20 | 20 | — |

### 3.2 Punjab — Class 10 🟡
| Subject | Total | MCQ | Short Q | Long Q | Practical |
|---|---|---|---|---|---|
| Mathematics | 75 | 15 | 36 | 24 | — |
| Physics | 60 | 12 | 30 | 18 | (10) |
| Chemistry | 60 | 12 | 30 | 18 | (10) |
| Biology | 60 | 12 | 30 | 18 | (15) |
| Pak Studies | 50 | 10 | 24 (2 × "6 of 9") | 16 (attempt 2 of 3) | — |
| English | 75 | 19 | see §3.4 | see §3.4 | — |
| Urdu | 75 | 15 | — | 60 🟠 | — |

> 🟠 Some aggregators publish Class-10 Islamiat/Pak Studies at 100 marks (older scheme) while current pairing schemes show 50. Both will be seeded as separate pattern versions.

### 3.3 HSSC (Class 11 & 12), Punjab 🟡
- Generic science paper: **total 100 = Objective 20 + Subjective 80.**
- Mathematics 1st year (verified breakdown): MCQs 20 → **Q2–Q4 short questions**, 8 parts each @2 marks, attempt any 6 in each (= 48 marks) → **Q5–Q9 long questions** @8 marks, attempt any 3 (= 24 marks).
- Chemistry/Physics/Biology: long questions in **paired chapters** — Q(n) has Part (a) from one chapter and Part (b) from its paired chapter. This "chapter pairing with internal choice" is *the* defining mechanic of Pakistani board papers and must be a first-class concept in our schema.
- English 11/12 Objective 20 (10 synonyms + 5 textbook + 5 verb-form MCQs) and a 80-mark structured subjective section (short questions 7/10, poem questions 5/8, play questions 3/5, letter/application 10, story 10, punctuation 5, pair-of-words 5, translation/essay 15).

### 3.4 The reality that breaks a 3-bucket data model 🔵
English and Urdu are **not** MCQs/short/long. Class 9 English is: 19 MCQs split across 4 labelled parts (verb forms, spellings, meanings, grammar) + short questions 5/8 + translation 2/3 + poem summary/stanza 5 + idiom sentences 5/8 + letter/story/dialogue 8 + comprehension 10 + tenses 5/8 + voice 5. Urdu 9 is MCQs + **تشرِیح (explanation of poetic stanzas)** + khulasa (summary) + گرامر + letter/application.
**Design consequence:** the schema must support a generic **`item_type`** enum (`mcq`, `short`, `long`, `translation`, `summary`, `comprehension`, `letter`, `essay`, `explanation`, `numerical`, `practical`, `punctuation`, `idioms`, `grammar_transform`, …) with per-section attempt rules (`attempt_n_of_m`), mark-per-item, and chapter-pairing groups. RSP's "MCQ/short/long" modelling is exactly why English/Urdu support in this genre is mediocre.

### 3.5 Other boards
| Board | Pattern facts 🟡 | Confidence |
|---|---|---|
| **FBISE (Federal)** | **New pattern (Inclusive Scheme of Studies 2024): 50% MCQ / 50% descriptive** for Math, Physics, Chemistry, Biology, CS at SSC & HSSC. Class 9 Math: 48 MCQs ×0.75 = 36 + Section B 7×3 = 21 + Section C 3×6 = 18 = **75**. Phy/Chem/Bio/CS: 60 MCQs ×0.5 = **30** + 3×6 = 18 + 2×6 = 12 = **60**. Fully effective **2027 first annual** (9th/11th pilot in 2nd annual 2026; 10th/12th follow if they had it in the prior class). Legacy English SSC-I model paper: Section A 15 MCQ (20 min), B 39, C 21 = 75. Pak Studies: A 10 + B 8/11 = 24 + C 2/3 = 16 = 50. | ✅ official FBISE PDF + secondary |
| **Sindh (BISE Karachi/Hyderabad/Sukkur/Mirpurkhas)** | Class 9 science: **60 marks = A 12 MCQ + B 30 + C 18**. Class 9 English (Sindh): A 15 + B 36 + C 24 = 75. HSSC-I Karachi model 2025: Physics Paper I — MCQ 17 (20 min), Section B 18 (attempt 9 parts), Section C 32. Papers are split into Paper I/Paper II for some subjects. | 🟡 |
| **KPK** | Class 9 totals: English 100, Urdu 75, Islamiyat 75 (+ Mutalia Quran Hakeem 50 variant), Math/Phy/Chem/Bio 75 each → ~550 total. Item-level split not published on the sources found → **seed provisional, verify against official model papers.** | 🟠 |
| **AJK** | Generally mirrors Punjab pairing schemes (freebooks.pk publishes Punjab + AJK together). Seed as Punjab-derived with board override. | 🟡 |

### 3.6 SLO-based assessment & PECTAA — the direction of travel ✅
- Punjab boards have moved under the **Punjab Examination & Assessment Authority (PECTAA)**; 2027 pairing schemes are described as **SLO-based**, and the general weighting is quoted as **20% MCQ / 30% short / 50% long-analytical** for many subjects (subject-specific tables override this).
- Studies of Pakistani board papers (e.g. ERIC EJ1308485, Engl. grade XII Sindh 2014–18) found **74% lower-order / 26% higher-order** Bloom levels — i.e. real papers are Bloom-skewed, and teachers get no help balancing them. 🔵 **This is the single best differentiator we can ship: a live "Bloom balance meter" on the paper editor.** No competitor offers it.

### 3.7 What a "pairing scheme" means, mechanically 🔵
A pairing scheme (تقسیمِ ابواب) answers four questions per subject/class:
1. **MCQ quota per chapter** (e.g. 10th Physics: 1 MCQ from each of Ch 10–21).
2. **Short-question pools**: chapters grouped into baskets, each question asks "attempt 6 of 9 from chapters {A,B,C}".
3. **Long-question pairing**: which two chapters combine into one question with internal choice (Q.4 from Ch5; Q.6 = part (a) Ch6 4 marks + part (b) Ch8 4 marks).
4. **Compulsory vs optional** items (e.g. 9th Pak Studies Q.6 both halves compulsory; 10th Pak Studies covers **only Ch 5–8** because Ch 1–4 were examined in Class 9).

→ Schema needs: `pairing_groups` (chapter sets), `chapter_quotas` (min/max items per chapter per section), `attempt rules`, and `chapter scoping by class` (a Class-10 paper may exclude chapters examined in Class 9).

---

## 4. Question-bank source landscape & legal stance ⚠️

> **⚠️ UPDATE (end of Phase 1):** this section's original "use as reference" framing was too soft. A live robots.txt + copyright audit (see `DATA_SOURCES.md` and `docs/02-question-bank-acquisition.md`) produced one **hard blocker** and one **major win**. Summary: **PCTB textbooks may not be ingested at all** — the Board's notice reserves all rights for "viewing/personal use only" and the book imprint expressly forbids use *"for preparation of test papers, guidebooks, keynotes and helping books."* Meanwhile **UrduMMLU (CC-BY-4.0)** turned out to be a legitimate 26,431-question native-Urdu bank with board+year provenance. The ingestion strategy was rebuilt around those two facts.

| Source | What it has | Usable how |
|---|---|---|
| **Taleem360** | Chapter-wise test papers, MCQs, notes, past papers, model papers, pairing schemes for 9–12 | Reference for structure/pairing data; **do not bulk-copy copyrighted notes** |
| **Prep by PGC** (app) | 5,000+ MCQs, 4,000+ short, 1,000+ long, past papers, 1,500+ videos | Benchmark for bank scale; content is proprietary |
| **freebooks.pk / Zahid Notes / Hira Academy / ilmkidunya** | Full published pairing schemes & paper patterns with per-question marks | **Primary source for pattern seeding** (facts about public exams = low risk; record source URL) |
| **Official board model papers** (fbise.edu.pk, biek.edu.pk, BISE sites) | Authoritative model papers & SLO documents | Highest-trust pattern source; cite directly |
| **PTB textbook exercises** | The canonical MCQ/short/long items teachers already use | 🔵 Include **teacher-authored** items in the same style; PTB exercise text is government-published, but we'll still default to authoring/importing rather than scraping |

**Policy the app will enforce:** every question row carries `source_type` (`authored`, `textbook_exercise`, `past_paper`, `imported`, `ai_generated`), `source_url`, and `license_note`. Past-paper questions are tagged board+year+session and are *facts about public exams*; third-party notes/commercial banks are never scraped into seed data. The importer is a **teacher-uploads-their-own-CSV/Excel** path, which is how real schools will bulk-load anyway.

---

## 5. Open-source landscape — what to reuse (ideas, not code)

| Repo / project | Reusable insight |
|---|---|
| `Ahtsham25/Test-Maker-By-Shami-Academy` (Kotlin/Compose, Urdu README) | **Content-as-a-repo** data layout: `index.json` → `class_9/subjects.json` → `class_9/physics/chapters.json` → `ch1/mcq.json`, `short.json`, `long.json`. Perfect template for our **seed-data JSON + bulk import** format, and proof that a Nastaliq RTL Pakistani paper tool is wanted. Also: free-first-book/first-chapter + rewarded-ad unlock (mobile monetization if we ever ship an app). |
| `Niraj-Kamdar/question-paper-generator` (Flask, MIT) | **Constraint-based selection**: difficulty, cognitive level, unit-wise mark distribution, question type — and *"do not repeat previously asked questions"*. Our generator should adopt the non-repetition ledger. |
| `TheFierroS/askesis` (Next.js + FastAPI + RAG + LaTeX judge loop) | Pipeline shape for AI generation: extract → chunk → retrieve → **generate → judge with a different model → dedupe vs pool**. Directly applicable to "generate questions from a PTB chapter PDF". |
| `heshengtao/exameow` (Apache-2.0, local-first) | XLSX import/export **with smart column mapping**, shuffle questions/options, wrong-question tracking. Our CSV/Excel importer UX should mirror this. |
| Generic bank REST APIs (e.g. `pedroufv/exam`) | Confirms the standard REST surface: bank → paper assembly → attempt. Nothing novel; we beat it on pattern/SLO modelling. |

---

## 6. "Ultimate feature set" — prioritised for our clone

### Tier 1 — must have for MVP (the thing must actually be better, not just reprinted)
1. Multi-tenant: School → Admin → Teacher → (Student read-only) with JWT auth + refresh.
2. Question bank: typed items, chapter/SLO/Bloom/difficulty/board-year metadata, tags, full-text search, filters, CSV/Excel import with column mapping.
3. **Generic section engine** (item types, attempt N of M, marks-per-item, chapter-pairing groups) — not MCQ/short/long only.
4. Paper generator: auto (constraint-satisfying) **and** manual pick-and-place, drag-drop reorder, shuffle with **stored seed** for reproducible A/B variants.
5. Board patterns: seeded (Punjab all subjects 9–10, 11–12 science/English/Urdu, FBISE new + legacy, Sindh, KPK provisional, AJK) + admin-editable custom patterns.
6. PDF export: cover/header with logo & branding, watermark, instructions, roll-number block, **separate objective/subjective**, **OMR bubble sheet**, **separate answer key**, page numbers/paper code.
7. Live preview + inline editing + show/hide answers toggle.
8. Bilingual English/Urdu with real Nastaliq RTL (verified in this sandbox — see §7).

### Tier 2 — differentiators (what RSP and the market lack)
9. **Bloom/SLO balance meter** + difficulty distribution chart on the paper being built (live, with warnings).
10. **Past-paper provenance**: "Board: BISE Lahore, Year 2024, Session I" badges + a "recently used" ledger to avoid repeating questions.
11. **A–Z / Set-B variants** with distinct seeds and a variant cover code (anti-cheating, like PaperGenius markets).
12. Analytics: question usage, coverage heat-map by chapter, generation history, per-teacher stats.
13. Version history + collaborative editing (optimistic locking, `paper_revisions` snapshots, collaborator roles).
14. Exports beyond PDF: **DOCX** (editable), **Moodle XML / QTI 2.1**, CSV/Excel of the paper, answer-key-only sheet.

### Tier 3 — later
15. AI question generation from uploaded chapter PDFs (RAG + judge loop, provider-abstracted: OpenAI/Gemini/self-host).
16. PWA offline bank browsing; Moodle/Google Classroom push; student self-test mode; entry-test/MDCAT style banks; practical exam & viva sheets; syllabus coverage planner.

---

## 7. Technical feasibility probe (run in this sandbox, 2026-10-07) ✅

Not theory — I actually ran it before writing this report:

| Probe | Result |
|---|---|
| Python 3.13.16, Node v20.20.2, npm 10.8.2 | ✅ present |
| SQLite 3.46.1 | ✅ dev DB ready |
| PostgreSQL server | ❌ not installed → dev on SQLite, Postgres via Docker Compose for prod (as the brief already allows) |
| WeasyPrint 70.0 install (pip) | ✅ works — Pango 1.0 / pangocairo / gobject / cairo / harfbuzz / fontconfig all present in the image |
| fpdf2 + arabic-reshaper + python-bidi | ✅ installed as the pure-Python fallback path |
| Fonts: Noto Nastaliq Urdu + Noto Naskh Arabic (variable TTF) from Google Fonts repo | ✅ downloaded; `apt-get`/`sudo` also available for system fonts (Jameel Noori if licensed locally) |
| **End-to-end PDF render test** — A4 page, English + Urdu Nastaliq RTL, rotated watermark, OMR bubble circles, `F = ma`, `v² = u² + 2as`, √2, ½mv², footer "Page 1 of 1" | ✅ **Correct Nastaliq shaping, correct RTL, math glyphs fine.** Evidence: `docs/evidence/pdf-render-probe.pdf` and `.png` |

🔵 **Consequence:** WeasyPrint (HTML/CSS → PDF) is the right primary renderer — not ReportLab. Pango gives us HarfBuzz-quality Arabic shaping for free, and CSS gives us the whole print layout (watermark, headers, OMR grid, page breaks) without a layout engine of our own. ReportLab would have required manual Arabic shaping workarounds (`arabic-reshaper`+`bidi`) and manual positioning of every OMR bubble.

---

## 8. Research conclusions → what we build

1. **Differentiate on workflow, not on "paper generation"** — accounts, shared banks, SLO/Bloom intelligence, provenance, analytics, LMS export.
2. **Model papers as data**: generic item types + attempt rules + chapter-pairing groups, because English/Urdu don't fit MCQ/short/long and pairing schemes change yearly.
3. **Every pattern row is versioned and source-cited**, with `provisional` flags surfaced to teachers — this is how we stay honest when boards revise schemes (PECTAA/FBISE 2027 changes are live right now).
4. **PDF is the product surface** — it must be print-perfect, bilingual, watermarked and OMR-complete. Verified feasible here.
5. **Never scrape commercial banks**; import is a first-class teacher feature, seed content is authored + public-past-paper facts.
6. **AI is phase 2**, behind a provider-agnostic interface, using the askesis generate→judge→dedupe pattern.
