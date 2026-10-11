# Seed Content Strategy — FINAL

**Document status:** ✅ SUPERSEDES the seed strategy in `01-research-report.md` §4/§6 and `DATA_SOURCES.md` §6.
**Decision of record:** User selected **Option 1 — "Accept as proposed"** (Tier A seeded; Tier B quarantined with full provenance in `/admin/sources`).
**Date:** 2026-10-07 · **Review cadence:** quarterly, or on any board/licence change.

---

## 0. Scope of this document

This document converts the seed-content decision into a legally-defensible and operationally-foolproof specification. It defines **what may be ingested, by whom, under what licence, how it is enforced in code, and what every generated artefact must disclose.**

**Nothing in this document is legal advice.** It is a risk-managed engineering position prepared so that qualified counsel can review it cheaply. Where a decision carries legal risk, it is labelled rather than buried.

---

## 1. Legal position — risk-adjusted, not risk-free

### 1.1 Plain statement

> **This plan is risk-adjusted, not risk-free.** We are reducing exposure by (a) preferring a permissively-licensed dataset, (b) keeping the highest-risk content behind an explicit, logged, per-school opt-in, (c) disclosing provenance on every generated artefact, and (d) building a takedown path. **We are not eliminating risk.** A rights-holder could still object to the Tier A subset, and the correct response to that objection is a documented takedown process, not an argument.

### 1.2 Acknowledged limitation 1 — CC-BY-4.0 covers the packaging, not necessarily the questions

UrduMMLU is published under **CC-BY-4.0**. That licence is granted by the **dataset publisher (MBZUAI)** over **the dataset** — the selection, arrangement, annotation, normalisation and metadata (including the human-annotated answer keys and the level/subdomain/provenance labels they added).

It is **not self-evident** that the publisher held the rights to relicense the **underlying question text**, which was authored elsewhere:

- **1,691 Tier A rows** originate from **publicly released board examination papers** (FBISE 1,460; BISE Multan 2025 231). Who owns copyright in a board's examination question is **not addressed explicitly** in Pakistani statute; the reasonable presumption is the examining board.
- **25,282 Tier B rows** originate from **third-party MCQ websites** (Ustad 360, MCQ Times, TestPoint PK, eTest, ExamAunty, GoTest, PakMCQs), each of which authored its own text.

**Consequence:** we treat CC-BY-4.0 as a sufficient licence for *the compilation and its metadata*, and as an **incomplete** basis for the underlying text. Hence the tiering. Tier A is small, board-sourced and publicly-released; Tier B is large and upstream-authored and is therefore gated.

### 1.3 Acknowledged limitation 2 — board past papers are a grey area under the Copyright Ordinance 1962

BISE/FBISE past papers and model papers are **publicly released for students**. Every Pakistani education site reproduces them. These are facts about what we *observe*, not a licence. Under the **Copyright Ordinance, 1962 (XXXIV of 1962)**:

| Provision | What it says | Why it matters here |
|---|---|---|
| **s.57(1)(h)** | Not infringement: *"the reproduction or adaptation of a literary, dramatic, musical or artistic work — (i) in the course and for the sole purpose of instruction, whether at an educational institution or elsewhere, where the reproduction or adaptation is made **by a teacher or a pupil** otherwise than by the use of a printing process; or (ii) **as part of the questions to be answered in an examination**; or (iii) in answers to such questions."* | The classic teacher-sets-a-test use is **expressly exempt**. This is the strongest available footing — **but see §1.4.** |
| **s.57(1)(b)(ii)** | Fair dealing for reporting current events *"as part of the questions to be answered in an examination"* | Supports narrow examination use, not bulk republication. |
| **General fair-dealing jurisprudence** | Fair dealing tends to fail where the user *"compete[s] with the copyright holder"* or seeks to *"derive profits from such competition."* | ⚠️ **This is the crux of our exposure.** We are a commercial product whose bank competes with the rights-holders' own study materials. |

**Bottom line:** commercial reuse of board questions in a paid shared bank is a **genuine grey area**, not a settled permission. We proceed on the basis of public release + full attribution + low volume + a takedown process, and we say so out loud.

### 1.4 The distinction that shapes the whole architecture ⭐

**s.57(1)(h) protects a *teacher's* use. It does not obviously protect *our* pre-loading and redistribution.**

The clause is drafted for reproduction *"made by a teacher or a pupil"*, *"for the sole purpose of instruction"*, *"otherwise than by the use of a printing process"*. Our platform is none of those things: we are a **commercial intermediary** ingesting content and reproducing it **via a printing process** for many schools at once.

This produces a design rule that is as much a product principle as a legal one:

> **The customer may do what the customer is entitled to do. We build the tool; we do not launder the content.**
>
> - ✅ A **teacher/school** importing their own question bank (including PTB exercise questions) is exercising the s.57(1)(h) exemption. **We support this fully** — the CSV/XLSX importer is a Tier 1 feature, and the UI should say so plainly.
> - ❌ **We** will not pre-load PCTB textbook content into a bank we commercially redistribute. That is Tier "X" below.

This is why the PCTB extractor ships **disabled**, and why the importer is a first-class feature rather than an afterthought. It is also why the strategy is defensible: the risky act stays with the party who holds the exemption.

---

## 2. The four tiers

| Tier | Content | Volume | Basis | Default state |
|---|---|---|---|---|
| **A** | UrduMMLU rows whose provenance is an **official board** (FBISE, BISE Multan 2025) | **1,691** | CC-BY-4.0 compilation + publicly-released board papers + attribution | ✅ **Seeded, available to all teachers** |
| **B** | UrduMMLU rows whose provenance is a **third-party MCQ website** | **25,282** | CC-BY-4.0 compilation only; upstream authorship disclosed | 🅱️ **Ingested, `status='quarantined'`, per-school opt-in** |
| **C** | **Authored** original Short & Long items (no dataset supplies subjective questions) | ~200 target | Our own work — `license='original'` | ✅ Seeded |
| **X** | **PCTB textbook content** | 0 | ❌ Expressly forbidden (see §1.4) | 🚫 **Never ingested by us.** Available only via customer-side import under s.57(1)(h). |

---

## 3. TIER A — specification

### 3.1 Availability
Seeded and **available to all teachers by default**, in all schools, in search and in the paper generator. Treated as the baseline bank.

### 3.2 Mandatory per-row fields
Every Tier A `questions` row **must** store all six fields. Any row missing any field **fails ingestion** (see §5.1, enforcement).

| Field | Value for Tier A |
|---|---|
| `source_dataset` | `MBZUAI/UrduMMLU` |
| `source_url` | `https://huggingface.co/datasets/MBZUAI/UrduMMLU` |
| `license` | `CC-BY-4.0` |
| `license_url` | `https://creativecommons.org/licenses/by/4.0/` |
| `attribution_text` | `Source: MBZUAI/UrduMMLU (CC-BY-4.0) · Original: {src_name}` — e.g. `Original: BISE Multan 2025` |
| `ingested_at` | UTC timestamp of the ingestion run |

Additionally retained for lineage: `source_type='past_paper'`, `board_id` (parsed from `src_name`), `year` (parsed), `upstream_source_name` (`src_name`), `upstream_source_url` (`src_url`).

### 3.3 PDF obligations — binding on the renderer

> **Scope note (Slice 5).** These were written for the PDF because the PDF was the only
> artefact a school could hand to a student. Slice 5 adds two more — an editable **DOCX** and
> a **QTI 2.1** package — and they are bound by **the same three obligations**, presented in
> each format's own idiom. They are implemented once, in `app/export/obligations.py`, and
> consumed by all three renderers, because the moment two renderers each decide for
> themselves what the duties are is the moment one of them forgets. Per-format tests assert
> the dataset name, the licence, the verbatim footer string and the `/licenses` link survive
> in the DOCX body *and* its real Word footer, in the QTI package's `ATTRIBUTION.txt`, in the
> LOM metadata and in every item's `qtimetadata` (`backend/tests/test_slice5_export.py`).

These are **hard requirements**, not styling preferences. An artefact that violates them is a defect.

1. **Footer attribution on any paper containing a Tier A question:**
   > `Contains questions from UrduMMLU (CC-BY-4.0). See /licenses/urdummlu.`
   Rendered in the footer of **every page** of that paper. Conditional: if a paper contains **no** Tier A question, the line is omitted (and replaced by nothing, not by a broken link).

2. **"About This Paper" block on the last page of every PDF**, listing **all** datasets used in that paper with licence and link:
   ```
   ABOUT THIS PAPER — SOURCES & LICENCES
   • Question bank: urn:…/papers/1234  ·  Generated 2026-10-07  ·  42 questions
   • MBZUAI/UrduMMLU — CC-BY-4.0 — https://huggingface.co/datasets/MBZUAI/UrduMMLU
        ↳ original examination source: FBISE (Federal Board) · BISE Multan 2025
   • Authored content (original) — Shaheen Academy teachers
   • Licence details: https://<host>/licenses
   ```
   Rendered even when only authored content is used (then it simply lists authored content).

3. **Public `/licenses` page** — lists every third-party source with licence, URL and the **exact required attribution string**, generated **from the `questions_sources` table** (never hardcoded), plus a takedown contact.

### 3.4 Attribution must not be removable
Teachers may change branding, watermark, header, fonts and layout. They **may not** suppress the attribution footer or the About This Paper block. Admin UI presents these as read-only with an explanation.

**A fourth case arrived in Slice 6, and it inverts the duty (R-40).** AI-generated items
carry **no third-party rights** — nothing is owed to anyone for them. So the attribution
machinery stays silent, and silence here is dangerous: a paper made of model output with
no footer would read, to a parent or a moderator, exactly like a paper a teacher wrote.
The duty is therefore the inverse of attribution — **do not let it pass as board work**.
`obligations.py` gained `contains_ai`; the footer states it on every page, the About page
explains it in full and says plainly that these are *not board questions*, and the item
keeps its `[AI-generated]` badge for life regardless of who approves it.

> **A renderer must never keep its own copy of these paragraphs (R-41).** When the fourth
> case was added, the DOCX and QTI picked it up from `obligations.py` while the PDF carried
> on saying "All items are original, authored works" — because `paper.html` had its own
> inline prose. Centralising the *facts* is not enough; the *words* must be centralised
> too, because it is the words that drift. The template now renders `about_paragraphs`.

**And the honest limit of that, stated rather than implied (Slice 5, R-36):** the PDF cannot
be suppressed because the renderer owns the footer. The **DOCX can** — it is editable by
design, and a school can delete a Word footer. That trade was made deliberately: an
un-editable export is one schools retype, which loses the attribution *and* the provenance.
So the DOCX carries the obligations in a repeating Word footer **and** in the body, and needs
no lock to be useful; the risk is logged as accepted rather than claimed as mitigated.

---

## 4. TIER B — specification

### 4.1 Ingested but quarantined
All 25,282 third-party-sourced rows are **ingested into the database** with:

| Field | Value |
|---|---|
| `status` | **`quarantined`** |
| `source_dataset` / `source_url` / `license` / `license_url` / `ingested_at` | as Tier A, same six-field rule |
| `upstream_source_name` / `upstream_source_url` | the authoring site (e.g. `Ustad 360`) |
| `quarantine_reason` | `upstream authorship: third-party MCQ site; not board-sourced` |

### 4.2 Hidden from teachers by default — everywhere
Quarantined rows are **invisible** by default in:
search · filters · chapter listings · question counts · the paper generator · analytics · exports.
They are visible **only** in `/admin/sources` (counts and provenance), to school admins.

### 4.3 The only exposure path
A per-school setting, **exact label: `Enable Tier B question pool`**, default **`OFF`**.

> ⚠️ **Your instruction was truncated at "Flipping the t…".** The following is my **inference** and needs your confirmation:
> Flipping the toggle **ON**:
> 1. reveals the **`Enable Tier B question pool`** consent dialog requiring an explicit acknowledgement (**"I confirm this school has the right to use these questions"**);
> 2. requires a typed confirmation, not a single click;
> 3. writes an **immutable `audit_logs` entry** (user id, school id, timestamp, IP, user agent, previous and new value, acknowledgement text version);
> 4. scopes exposure to **that school only** — the global/shared bank is never modified, and no other school is affected;
> 5. is **reversible** at any time, and turning it OFF immediately re-hides the rows (already-generated papers are unaffected but their About This Paper block continues to disclose the source);
> 6. triggers the Tier B attribution strings in §4.5.

### 4.4 Never in the global bank
A quarantined row can never be promoted to a global/approved question by any automated process. Promotion requires a deliberate administrative act with provenance retained, and is out of scope for the MVP.

### 4.5 Disclosure obligations
Any paper containing Tier B content gains an additional, non-removable footer line naming the **upstream** authoring source, and the About This Paper block lists each upstream source separately.

---

## 5. Enforcement — "operationally foolproof", not policy-by-document

Documentation is not a control. Each rule above is enforced by a mechanism:

| # | Rule | Mechanism |
|---|---|---|
| 5.1 | Tier A/B rows cannot be ingested without all six provenance fields | **Ingestion hard-fails at the loader**: `dataset_loader.py` validates the six-field contract per row and rejects the row (counted in `import_jobs.rows_failed`) rather than inserting NULL provenance. DB: those six columns are `NOT NULL` for any row with `source_type IN ('past_paper','imported')`. |
| 5.2 | Quarantined rows are invisible by default | **Single query gate**: all reads go through `QuestionRepository.visible_to(school)`, which unconditionally appends `status != 'quarantined'` unless `school.enable_tier_b_pool` is true. **No router or service constructs its own query.** A lint test asserts no module outside the repository builds a `select(Question)`. |
| 5.3 | The generator can never pick a quarantined question | The generator consumes `QuestionRepository.visible_to(...)` — the same gate as 5.2. Explicit integration test: with Tier B OFF, generate 200 papers across all patterns and assert **zero** quarantined ids. |
| 5.4 | Attribution cannot be lost from a PDF | Attribution is emitted by the **same Jinja footer partial** that renders page numbers, so it cannot be omitted by a template author. **Snapshot test**: render every paper template fixture → extract text via PyMuPDF → assert the attribution string is present. CI fails otherwise. |
| 5.5 | `/licenses` cannot drift from reality | The page is rendered **from `questions_sources`**. A test asserts every distinct `source_dataset` value present in `questions` appears on the page. |
| 5.6 | PCTB content cannot be ingested by us | `pctb_pdf_extractor.py` **exits non-zero unless `ALLOW_PCTB_INGEST=true`**, printing the Board's notice verbatim. That env var is **not set** in any committed config (dev, prod, or CI). A CI check greps all config files and fails if the flag appears. |
| 5.7 | Tier B cannot be enabled silently | The setting is exposed only through the consent flow in §4.3, never through the API without the acknowledgement payload; the API rejects a bare `PATCH {enable_tier_b_pool: true}`. |
| 5.8 | Takedown path exists | `/licenses` carries a takedown contact; `docs/TAKEDOWN.md` defines a **72-hour** procedure: identify rows by `source_dataset`/`upstream_source_name`, set `status='archived'`, exclude from all reads, record the action in `audit_logs`. |

---

## 6. Risk register

*Owner is a role, to be mapped to a person before launch. Status values: Open · Mitigated · Accepted · Monitored.*

| Risk ID | Description | Likelihood | Impact | Mitigation | Owner | Status |
|---|---|---|---|---|---|---|
| **R-01** | CC-BY-4.0 on UrduMMLU covers the compilation/metadata but may not clear the **underlying board-paper question text** | Medium | High | Keep Tier A small (1,691 of 26,431) and board-sourced; retain per-row provenance; attribution on every artefact; takedown procedure (§5.8); review before paid launch | Legal counsel + Content Steward | **Open — mitigate** |
| **R-02** | Commercial reuse of **BISE past-paper questions** is a grey area under the Copyright Ordinance 1962; fair dealing weakens where the user competes commercially with the rights-holder | Medium | High | Rely on public release + full attribution + low volume; **never** claim a licence we don't have; honour takedowns in 72 h; keep attribution non-removable; obtain written counsel opinion before charging for access | Legal counsel | **Open — accepted with mitigations** |
| **R-03** | **Tier B (25,282 rows)** text was authored by third-party MCQ sites; CC-BY-4.0 is a grant from the aggregator, not the authors | High | High | Quarantined by default; per-school typed-consent opt-in; audit-logged; scoped per school; never promoted to the global bank; upstream source disclosed in-artefact | Platform Owner | **Mitigated by design** |
| **R-04** | PCTB textbook content is ingested by mistake, or ships in seed data | Low | Critical | PCTB extractor disabled + env-gated (§5.6); CI greps configs for the flag; no PTB text in seed; importer is customer-side under s.57(1)(h) | Backend Lead | **Mitigated** |
| **R-05** | UrduMMLU upstream **changes licence or withdraws** the dataset | Low | Medium | Pin a local snapshot + record SHA-256 of the parquet and `ingested_at`; keep `data/raw/` immutable; snapshot enables audit of exactly what we ingested, and when | Backend Lead | **Open — mitigate** |
| **R-06** | Attribution **regresses** out of a generated PDF | Medium | High | Single shared footer partial + PyMuPDF snapshot assertion in CI (§5.4) | Backend Lead | **Closed — test-gated** (`test_slice3_import.py::test_pdf_links_to_the_license_page`, `test_tier_b.py` disclosure assertions) |
| **R-07** | A school enables Tier B and **redistributes commercially** | Medium | Medium | Typed-consent dialog placing responsibility on the school; audit trail; per-school scope limits blast radius; disclosed upstream source makes the provenance visible | Platform Owner + School admin | **Accepted (contractual)** |
| **R-08** | **Question quality errors** (wrong answer keys) in imported content | High | Medium | Tier B quarantined by default; teacher flag/report button; correction audit trail; authored Tier C is human-reviewed; never present imported answers as board-verified | Content Steward | **Closed in Slice 4** — the flag/report button, the reviewer's correction path (`fixed` may carry the edit), the audit trail, and the *automatic removal of a flagged question from the draw* all exist and are test-gated |
| **R-09** | Public **`/licenses` page drifts** from the real source set | Medium | Medium | The page is built from `backend/seed_data/sources.json` (licence facts) merged with **live counts from the database** in one shared builder (`app/licensing.py`), so the admin view and the public page cannot disagree. `test_licenses_endpoint_is_public_and_complete` asserts the public endpoint names every source with a licence URL, attribution text and limitation statement, and that the exclusions are published too | Backend Lead | **Closed in Slice 3 — test-gated** |
| **R-10** | The **s.57(1)(h) teacher exemption is misread as a platform exemption** | Medium | High | Documented distinction (§1.4); importer is customer-side; we never pre-load PCTB; onboarding copy states the customer is the user of record for their own imports | Legal counsel | **Open — documented** |
| **R-11** | Attribution footer is perceived as **aesthetic pollution** by teachers, prompting suppression attempts | Medium | Low | Small footer type; full detail on the last page only; explain *why* it's there in the UI; suppression is not technically possible | Design | **Accepted** |
| **R-12** | **Board pattern data is wrong** (many patterns are provisional and sources conflict by syllabus year) | Medium | High | Every pattern row carries `status(provisional|verified)` + `source_url`; provisional patterns are **labelled in the UI** so the teacher verifies marks before use | Content Steward | **Open — mitigate** (see `RISK_REGISTER.md` R-12, where the two schemes were dated and sourced in Slice 1.5) |
| **R-13** | A **rights-holder complains** | Low | High | 72-hour takedown procedure; `questions_sources` gives instant row identification; ability to archive a whole dataset with one command | Platform Owner | **Open — procedure ready** |

---

## 7. Consequences for the build (binding on Slice 1 and beyond)

| Requirement | Where it lands |
|---|---|
| Six-field provenance on every ingested row | `dataset_loader.py`, `questions` schema (Slice 1) |
| `status='quarantined'` + `QuestionRepository.visible_to()` single gate | Repository layer (Slice 1 — must exist **before** the generator, so no unprotected query is ever written) |
| Footer attribution partial + PDF snapshot test | PDF renderer (Slice 1) |
| "About This Paper" last-page block | PDF renderer (Slice 1) |
| Public `/licenses` page generated from `questions_sources` | **Done — Slice 3** (`/licenses`, linked from every PDF's About page) |
| Tier B consent dialog + audit logging | **Done — Slice 3** (versioned disclaimer, `tier_b_consents`, `tier_b_usage`) |
| Teacher CSV/XLSX import with provenance tagging | **Done — Slice 3** (`/question-bank/import`, `source_type='teacher_imported'`) |
| Flag-this-question + review queue | **Done — Slice 4** (`/admin/review`, open flags held out of the draw) |
| `docs/TAKEDOWN.md` | Slice 2 *(still outstanding — see README §6)* |
| Counsel review before any paid launch | Pre-launch gate |

**Note on Slice 1 scope:** your slice definition excludes Tier B, provenance badges and the admin panel — consistent with this document. Slice 1 must still ship the **footer attribution**, the **About This Paper block**, and the **`visible_to()` gate**, because those are architectural and cannot be retrofitted safely.

---

## 8. Items needing your confirmation

1. ~~**The truncated Tier B clause**~~ — **ANSWERED 2026-10-07: the §4.3 inference is correct and is now the canonical spec.** The user added two clauses of their own — *reversible* and *upstream disclosed* — both implemented: a SchoolAdmin can disable at any time with immediate effect while generated papers stay viewable, and every paper's "About This Paper" section states the pool's state even when the paper uses none of it.
2. **Author names to map to Owner roles** in §6 *(still open; required before launch)*.
3. **Do you want a counsel review commissioned before launch?** *(Still open. My recommendation stands: before launch, and before charging money — R-01/R-02 are the two risks that matter, and nothing built in Slices 3–4 changes them.)*
