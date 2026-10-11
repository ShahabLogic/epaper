# Phase 3 — Architecture, Database Schema & Implementation Plan

> **Status: AWAITING YOUR CONFIRMATION.** Four decisions are listed in §7. Everything below is designed and de-risked; no application code has been written yet, per your instruction to wait.

---

## 1. High-level architecture (text diagram)

```
                     ┌──────────────────────────────────────────────┐
                     │   Teacher / School admin  (browser, mobile)  │
                     └───────────────────────┬──────────────────────┘
                                             │ HTTPS
             ┌───────────────────────────────▼───────────────────────────────┐
             │  NEXT.JS 14+  (App Router, TypeScript strict, Tailwind,       │
             │  shadcn/ui)                                    Vercel        │
             │  /login /register /dashboard /question-bank                  │
             │  /paper-generator (wizard) · /paper/[id]/edit (dnd-kit)      │
             │  /paper/[id]/preview · /admin/sources · /settings            │
             │  NextAuth.js  ── JWT (access+refresh) ──► FastAPI            │
             │  PWA shell (offline bank browse)                             │
             └───────────────┬───────────────────────────┬──────────────────┘
                             │ REST /api/v1              │ PDF bytes (stream)
             ┌───────────────▼───────────────────────────▼──────────────────┐
             │  FASTAPI  (async, uvicorn+gunicorn)          Railway/Render  │
             │  routers: auth · questions · papers · boards · subjects      │
             │           analytics · sources · imports · exports            │
             │  services:                                                  │
             │    ┌──────────────────┐  ┌──────────────────────────────┐    │
             │    │ paper_generator  │  │ pdf_renderer (Jinja2 +       │    │
             │    │ constraint-solver│  │ WeasyPrint + Pango)          │    │
             │    │ + repeat-ledger  │  │  templates: cover, objective,│    │
             │    └──────────────────┘  │  subjective, OMR, answer-key │    │
             │    ┌──────────────────┐  └──────────────────────────────┘    │
             │    │ pattern_engine   │  ┌──────────────────────────────┐    │
             │    │ sections·rules·  │  │ exporters: DOCX · Moodle XML │    │
             │    │ chapter-pairings │  │ · QTI 2.1 · CSV              │    │
             │    └──────────────────┘  └──────────────────────────────┘    │
             │  SQLAlchemy 2.0 async + Alembic · Pydantic v2 · APScheduler  │
             └───────────────┬──────────────────────────────────────────────┘
                             │ asyncpg                        │
        ┌────────────────────▼──────────────┐   ┌──────────────▼─────────────┐
        │  PostgreSQL 16 (prod)             │   │  Redis (optional, phase 2) │
        │  SQLite (dev) — same ORM layer    │   │  cache · rate-limit · jobs │
        │  FTS: tsvector+pg_trgm / FTS5     │   └────────────────────────────┘
        └───────────────────────────────────┘
                             ▲
        ┌────────────────────┴─────────────────────────────────────────────┐
        │  INGESTION PIPELINE (offline, CLI/cron — never in request path)   │
        │  scrapers/base_scraper.py  ── robots.txt + Content-Signal gate,   │
        │                              1 req/2 s, honest UA, run log       │
        │  dataset_loader.py         ── UrduMMLU / INCLUDE → questions      │
        │  board_pdf_extractor.py    ── pdftotext (EN) · tesseract (UR)     │
        │  pairing_scheme_parser.py  ── facts only: quotas, pairings        │
        │  deduplicator.py           ── rapidfuzz + normalised hash         │
        │  → data/raw/ (immutable) → data/processed/ → seed_data.json       │
        └──────────────────────────────────────────────────────────────────┘
```

**Why these choices**

| Decision | Reason |
|---|---|
| **WeasyPrint, not ReportLab** | Pango/HarfBuzz gives correct **Nastaliq shaping** and RTL for free; CSS gives us the whole print layout (watermark, OMR grid, page breaks, footers) without hand-placing content. **Verified in this environment** — `docs/evidence/pdf-render-probe.pdf`. ReportLab would have required `arabic-reshaper`+`bidi` workarounds and manual bubble positioning. |
| **Generic section engine, not MCQ/short/long columns** | English/Urdu papers don't fit three buckets (see `01-research-report.md` §3.4). `item_type` enum + `items_to_attempt` + chapter-pairing groups models every real board paper — including "attempt 6 of 9" and "Q.6 = part (a) Ch6 4 marks + part (b) Ch8 4 marks". |
| **Patterns are rows, not code** | Boards revise schemes annually (PECTAA, FBISE 2027 50%-MCQ reform). Each pattern carries `year`, `status(provisional|verified)` and `source_url`, so we can ship an update without a deploy, and we can label what we're unsure about. |
| **Async SQLAlchemy + Alembic from day one** | Postgres in prod / SQLite in dev with one ORM layer; migrations are a required deliverable. |
| **Ingestion is a CLI, not an API** | Scraping must never run inside a request; keeps the web tier fast and the compliance gate enforceable. |

---

## 2. Database schema

### 2.1 Identity & tenancy
| Table | Key columns |
|---|---|
`schools` | `id, name, logo_path, address, phone, watermark_text, header_json, created_at`
`users` | `id, school_id→schools, email(unique), hashed_password, full_name, role(admin\|teacher\|student), is_active, created_at`
`refresh_tokens` | `id, user_id, token_hash, expires_at, revoked`
`audit_logs` | `id, user_id, action, entity, entity_id, meta_json, created_at`

### 2.2 Curriculum
| Table | Key columns |
|---|---|
`boards` | `id, code(BISE-LHR\|FBISE\|BIEK…), name, province, is_active`
`syllabi` | `id, board_id, name, year, status(provisional\|verified), source_url`
`classes` | `id, level(1–12), label`
`subjects` | `id, code, name_en, name_ur, is_science, is_compulsory`
`class_subjects` | `id, class_id, subject_id, group, total_marks, theory_marks, practical_marks`
`chapters` | `id, class_id, subject_id, number, title_en, title_ur, `**`exam_scope_class_id`**`, is_carried_from_previous`
`slos` | `id, code, chapter_id, statement_en, statement_ur, bloom_level, source_url`

> `exam_scope_class_id` exists for a real quirk: 10th-class Pak Studies examines **only Ch 5–8**, because Ch 1–4 were examined in 9th. A naive chapter table cannot express that.

### 2.3 Question bank
| Table | Key columns |
|---|---|
`questions` | `id, school_id(NULL=global), class_id, subject_id, chapter_id, board_id, year, session, `**`item_type`**`, difficulty(easy\|medium\|hard), bloom_level(1–6), slo_id, marks, stem_en, stem_ur, answer_en, answer_ur, explanation, language(en\|ur\|mixed), `**`source_type`**`(authored\|textbook_exercise\|past_paper\|imported\|ai_generated\|licensed), source_name, source_url, license, license_note, status(draft\|approved\|quarantined\|archived), usage_count, last_used_at, created_by, created_at, updated_at`
`question_options` | `id, question_id, label(A–E), text_en, text_ur, is_correct, sort_order`
`tags` / `question_tags` | `id, name` / `question_id, tag_id`
`question_usage` | `id, question_id, paper_id, user_id, used_at` → **non-repetition ledger**

`item_type` enum: `mcq · short · long · numerical · translation · comprehension · summary · poem_explanation · letter · application · essay · story · punctuation · idioms · grammar_transform · practical · viva`

**Indexes:** `(class_id, subject_id, chapter_id, item_type, status)`, `(board_id, year)`, `(difficulty)`, `(bloom_level)`, `(source_type)`, GIN/`FTS5` full-text over `stem_en` + `stem_ur`, `pg_trgm` for dedupe.

### 2.4 Board patterns
| Table | Key columns |
|---|---|
`board_patterns` | `id, board_id, syllabus_id, class_id, subject_id, name, total_marks, duration_minutes, version, status, source_url, is_custom, created_by`
`pattern_sections` | `id, pattern_id, code(A/B/C), title_en, title_ur, item_type, section_marks, items_to_set, `**`items_to_attempt`**`, marks_per_item, instruction_en, instruction_ur, sort_order`
`pattern_section_rules` | `id, section_id, rule_type(chapter_quota\|pairing_group\|difficulty_mix\|bloom_mix\|compulsory), payload_json`
`chapter_pairings` | `id, pattern_id, section_id, group_label, chapter_ids_json, choice_type`

### 2.5 Papers
| Table | Key columns |
|---|---|
`papers` | `id, school_id, created_by, title_en, title_ur, board_id, pattern_id, class_id, subject_id, session_label, exam_date, duration_minutes, total_marks, header_json, watermark_text, show_answer_key, `**`shuffle_seed`**`, variant_code(A–Z), status(draft\|final\|published), version, created_at, updated_at`
`paper_sections` | `id, paper_id, pattern_section_id, code, title_en, title_ur, instruction_en, instruction_ur, items_to_attempt, marks_per_item, sort_order`
`paper_questions` | `id, paper_section_id, question_id, sort_order, marks_override, option_order_json, is_optional, group_label` — UNIQUE`(paper_section_id, question_id)`
`paper_revisions` | `id, paper_id, version, snapshot_json, changed_by, changed_at, note`
`paper_collaborators` | `paper_id, user_id, role(owner\|editor\|viewer)`

### 2.6 Provenance & operations
| Table | Key columns |
|---|---|
`past_papers` | `id, board_id, class_id, subject_id, year, session, pdf_url, local_path, extracted_count, source_url, license_note`
`questions_sources` *(the `Sources` table you asked for)* | `id, name, type(dataset\|website\|board\|authored), url, license, robots_status, robots_checked_at, permitted(bool), attribution_text, notes`
`import_jobs` | `id, user_id, filename, rows_total, rows_imported, rows_failed, mapping_json, error_log, created_at`
`ai_generation_jobs` | `id, user_id, chapter_id, pdf_path, provider, model, status, prompt_hash, items_generated, created_at`

---

## 3. API surface (`/api/v1`)

| Area | Endpoints |
|---|---|
Auth | `POST /auth/register` · `POST /auth/login` · `POST /auth/refresh` · `GET /auth/me`
Questions | `GET/POST /questions` · `GET/PATCH/DELETE /questions/{id}` · `GET /questions/search` · `POST /questions/import` (CSV/XLSX) · `GET /questions/export`
Papers | `GET/POST /papers` · `GET/PATCH/DELETE /papers/{id}` · `POST /papers/generate` · `POST /papers/{id}/sections` · `PUT /papers/{id}/questions` (bulk reorder) · `GET /papers/{id}/export?format=pdf\|docx\|moodle\|qti` · `POST /papers/{id}/variants` · `GET /papers/{id}/revisions`
Patterns | `GET /boards` · `GET /boards/{id}/patterns` · `POST /patterns` (custom) · `PATCH /patterns/{id}`
Curriculum | `GET /subjects` · `GET /classes` · `GET /chapters` · `GET /slos`
Analytics | `GET /analytics/usage` · `GET /analytics/coverage` · `GET /analytics/difficulty` · `GET /analytics/bloom`
Sources | `GET /sources` · `POST /sources/audit` (re-run robots check)
Admin | `GET/PATCH /admin/users` · `POST /admin/seed`

Swagger/OpenAPI auto-generated at `/docs`.

---

## 4. PDF templates (WeasyPrint + Jinja2)

| Template | Contents |
|---|---|
`cover.html` | School header + logo, paper title EN/UR, class/subject, session, time & marks, roll-number box, student-name box, **instructions block**, variant code |
`objective.html` | MCQ section with auto-lettered options, optional bilingual stem, embedded **OMR bubble grid** |
`subjective.html` | Short/long items with attempt rules ("Attempt any SIX of NINE"), chapter-pair grouping ("(a) … (b) …"), marks in the right margin |
`omr_sheet.html` | Standalone bubble sheet, header fields, per-question A–D circles, roll-number grid |
`answer_key.html` | Section-wise key (MCQ letters + short/long model answers), collapsed model-answer blocks |
`watermark.css` | Diagonal school-name watermark, print-safe opacity |
`shared.css` | `@page A4`, margins, footers (`Paper code · Page X of Y`), RTL rules, `@font-face` Nastaliq/Naskh, "subjective & objective on separate pages" |

**Urdu handling:** `dir="rtl"`, `line-height: 2.1` for Nastaliq diacritic clearance, Noto Nastaliq Urdu for body and Noto Naskh Arabic for compact numerals/tabular content. Verified working.

---

## 5. Implementation milestones (core first, then advanced — as instructed)

| # | Milestone | Deliverable | Est. |
|---|---|---|---|
| **M0** | Scaffold | FastAPI + SQLAlchemy async + Alembic + pytest; Next.js 14 TS strict + Tailwind + shadcn/ui; `docker-compose.yml` (Postgres+Redis); `.env.example`; **green build both sides** | 1 |
| **M1** | Auth & tenancy | School/user models, JWT access+refresh, roles, NextAuth wiring, `/login` `/register` `/dashboard` | 1 |
| **M2** | Curriculum seed | Boards (9 Punjab BISEs, FBISE, BIEK, KPK, AJK), classes 9–12, subjects, chapters from PCTB title lists, SLO scaffold | 1 |
| **M3** | Question bank + ingestion | Full CRUD, filters, FTS search, provenance fields; `dataset_loader` (UrduMMLU Tier A/B), authored short/long set, deduplicator; `seed_data.json`; `/question-bank` UI + `/admin/sources` | 2 |
| **M4** | Pattern engine | `board_patterns`/`pattern_sections`/rules/pairings + seeded patterns for the §3 tables of the research report, all with `source_url` and `status` | 2 |
| **M5** | Paper generator | Wizard (class→subject→chapters→pattern→auto/manual), constraint solver with difficulty & Bloom targets, seed-based shuffle, repeat-ledger, dnd-kit editor, live preview | 3 |
| **M6** | PDF export | All 6 templates, OMR, answer key, watermark, variants A–Z; print-perfect A4; DOCX via `python-docx` | 2 |
| ↳ | *M6 status after Slice 5* | **Variants A–Z ✅, OMR ✅, answer key ✅, watermark ✅, A4 ✅, DOCX ✅.** Not done: the six *print templates* (we ship one layout), and option-order shuffling per variant (D-07). `POST /papers/{id}/variants` is the endpoint the original API sketch called for; `GET /papers/{id}/export?format=…` was delivered as three explicit paths — `/pdf`, `/docx`, `/qti` — because a ZIP download is a header a teacher can see and a `?format=` CSV is not |
| **M7** | Testing & docs | pytest API suite, generation integration tests, Playwright E2E on the critical path, README, OpenAPI, deployment guides | 1.5 |
| **M8** | Advanced | Analytics dashboard, version history + collaborators, Moodle XML/QTI, PWA offline, AI generation (provider-agnostic) | 3+ |
| ↳ | *AI generation — delivered in Slice 6* | Provider-agnostic behind a one-method contract (`complete(system, user) -> str`): a deterministic offline provider and one OpenAI-compatible adapter covering OpenAI, Gemini's gateway, Groq, Together and self-hosted Ollama/vLLM. Pipeline is **ground → generate → validate → judge (a different provider instance) → dedupe → land as draft**, with a mandatory human approval gate. Grounding is lexical (chunk + retrieve), not embedding-based, so it needs no vector store and is reproducible | ✅ |
| ↳ | *M8 status after Slice 6* | **AI generation ✅ DONE.** QTI 2.1 ✅ (Slice 5). Still to come: Moodle XML and QTI 3.0 (D-08), analytics, version history, PWA. The AI work landed here rather than in its own milestone because it was always the last item in M8 and the pipeline needed the export path and the obligations module to exist first |

**Definition of "core done":** a teacher can log in, filter the bank, auto-generate a Class 9 Physics paper on the Punjab pattern, drag-reorder it, and download a print-ready PDF with OMR sheet and answer key. Everything else is layered after.

---

## 6. Risk register

| Risk | Severity | Mitigation |
|---|---|---|
| Board patterns change yearly (PECTAA / FBISE 2027 50%-MCQ reform) | High | Patterns as versioned data with `status` + `source_url`; provisional patterns are labelled **in the UI** so a teacher verifies before use |
| PCTB licensing blocks textbook-derived content | High | Content strategy already pivoted (§`DATA_SOURCES.md` §6) |
| Urdu PDF text extraction fails | Medium | OCR path installed and tested; never promised for non-OCR input |
| Nastaliq line-clipping in print | Medium | Probed and solved via `line-height: 2.1`; will be asserted in a PDF snapshot test |
| Scope: 9 feature groups in the brief | High | Milestones ordered so M0–M6 = a genuinely usable product before M8's advanced items |
| Third-party MCQ provenance (Tier B) | Medium | Quarantined by default + admin disclosure + attribution UI |

---

## 7. ⚠️ Four decisions I need from you before writing code

1. **Seed content strategy.** PCTB textbook content is legally blocked (`DATA_SOURCES.md` §2), so the seed is: 1,691 board-sourced UrduMCQs + ~200 authored English short/long questions + 25,282 quarantined rows behind an admin toggle. **Do you accept this, or do you have a licensed content source / want to commission a bigger authored bank?**
2. **Build sequence.** Research + plan only (now) → then core (M0–M7) → then advanced (M8)? Or would you like a **thin end-to-end vertical slice first** (login → 50 questions → generate → PDF) so you can see and click it in this session before I build the full core?
3. **Language of the seed/UI.** Urdu-first, English-first, or fully bilingual EN+UR across the UI *and* the seeded bank?
4. **Deployment target.** Keep the mandated Vercel (frontend) + Railway/Render (backend) + PostgreSQL? That shapes Docker/auth/CDN choices now. (Note: Postgres is not installed in this sandbox, so local dev here runs SQLite with Postgres via Docker Compose for prod — as your brief allows.)

> Answer these four and I'll start M0 immediately, in milestone order, with tests at each step.
