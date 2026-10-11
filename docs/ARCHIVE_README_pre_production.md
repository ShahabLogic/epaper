# PaperDesk — "Rising Stars Pakistan" clone & improvement

> ## ⚠️ DO NOT DEPLOY with seed passwords
> - Run `python -m app.create_user` (from `backend/`) to create real accounts. Seed accounts use development passwords.
> - Change `JWT_SECRET` to a random string of at least 32 characters.
> - Set `APP_ENV=production`. The server refuses to start otherwise-unsafe configurations (see `backend/app/startup_guard.py`).


**Current state:** ✅ **Slice 1** (one-click paper → preview → PDF) · ✅ **Slice 1.5** (pattern arithmetic verified against a board document; three patterns with visible provenance) · ✅ **Slice 2** (multi-tenant auth: schools, four roles, invite-by-link, tenant-isolated queries) · ✅ **Tier B** (quarantined third-party pool behind a versioned, per-school liability disclaimer) · ✅ **Slice 3** (CSV/XLSX import with column mapping, normalised provenance badges, public `/licenses`) · ✅ **Slice 4** (question-bank CRUD, flag-this-question + review queue, Bloom meter, SLO tagging) · ✅ **Slice 5** (**A–Z anti-cheating variants** with an honest overlap report, plus **DOCX** and **QTI 2.1** export carrying the same licence obligations) · ✅ **Slice 6** (**AI question generation**: provider-agnostic, grounded in your own chapter text, judged, deduped, and **unusable until a teacher approves it**) · ✅ **Slice 2.5** (**takedown**: `POST /api/super/sources/{source_id}/purge` and `/reinstate` — dry run by default, soft delete only, papers preserved with a withdrawal notice in every export, reversible, and every call written to an **append-only** audit table).
**Build sandbox:** SQLite + uvicorn + Next.js dev server (Docker is unavailable here — see *Deviations*).

---

## 1. How to run it locally

Two terminals. Nothing else — no Docker, no Postgres.

**Terminal 1 — backend (FastAPI, port 8000)**
```bash
cd backend
pip install -r requirements.txt -r requirements-dev.txt   # first run only (requirements-dev = test tools: pytest, playwright)
./scripts/reset_dev_db.sh              # optional: rebuild dev.db from seed (old file is backed up)
./run.sh                               # → uvicorn app.main:app --host 0.0.0.0 --port 8000
```
With `APP_ENV=development` (the default) the first startup creates `dev.db` and seeds it. The `[seed] {...}` line confirms what landed. Production (`APP_ENV=production`) never seeds at startup; see **Deploying** below.

```
[seed] {'schools': ['Demo School', 'Second School'], 'users': {...},
        'tier_a_mcqs': 50, 'tier_b_quarantined': 12, 'authored': 87,
        'slos': 36, 'patterns': 3}
```

**Terminal 2 — frontend (Next.js, port 3000)**
```bash
cd frontend
npm install                            # first run only
npm run dev                            # → next dev -H 0.0.0.0 -p 3000
```

**Open** <http://localhost:3000> — you are redirected to `/login`.

### Credentials

**Development only.** Seed accounts are created in `APP_ENV=development` (the default) and in the test environment. The demo passwords below are public, and the sign-in page offers click-to-fill for them only in development. Production shows an empty form and creates no demo accounts.

**Change these before any deployment.**

| Role | Email | Dev password | Lands on | Can do |
|---|---|---|---|---|
| **Platform admin** (SuperAdmin) | `super@paperdesk.pk` | `super123` | `/super` | Create schools, invite the first SchoolAdmin. **Belongs to no school and cannot read any school content** |
| **School admin** | `principal@school.pk` | `principal123` | `/admin` | Invite/revoke staff, Tier B toggle, **review queue** (`/admin/review`), audit trail |
| **Teacher** | `teacher@school.pk` | `physics123` | `/teacher` | Bank (read + author + edit + archive + report), import, generate papers |
| **Student** (read-only stub) | `student@school.pk` | `student123` | `/teacher` | Read the question bank only; every write and generate returns 403 |

Two more accounts exist purely so tenant isolation is testable: `principal@second.pk` (admin) and `teacher@second.pk` / `physics123` (teacher), both in **Second School**.

Passwords are stored as bcrypt hashes. Every request except sign-in and the public config carries a JWT; there is no auto-login and no dev-mode bypass.

**Testing (development).** The sign-in page lists these accounts with their passwords only when the server runs with `APP_ENV=development`. Use them to walk the app. Production never shows them and refuses to start while any account still uses a known development password.

### Create a user

Create an account from the command line. It is a real account: the password is stored as a bcrypt hash, the action is written to the audit log, and the password is never printed or logged.

```bash
cd backend
python -m app.create_user --email teacher2@school.pk --name "Second Teacher" \
    --role teacher --school "Demo School"          # prompts for the password
```

- `--role` is `super_admin`, `school_admin`, `teacher` or `student`. A `super_admin` takes no `--school`; every other role needs one (a name or a numeric id).
- The password must be at least 10 characters. Pass `--password` only if you accept that it lands in your shell history.
- The email must be new. In production, a known development password is refused.

School admins can also invite staff from the **Admin** page. The invite link is shown once, at creation, and the invitee sets their own password when they open it.

### Deploying (production)

Production refuses to start unless all of these hold (`app/startup_guard.py`):

- `APP_ENV=production`
- `JWT_SECRET` set to a random string of at least 32 characters (not the development key)
- every seed password set and none of them a known development password
- no existing account still verifies against a known development password

Create the accounts explicitly, then start the server:

```bash
APP_ENV=production JWT_SECRET="$(openssl rand -hex 32)" \
SUPER_ADMIN_PASSWORD=... SCHOOL_ADMIN_PASSWORD=... SLICE1_TEACHER_PASSWORD=... \
STUDENT_PASSWORD=... OTHER_TEACHER_PASSWORD=... \
python -m app.seed
```

#### Production checklist

Work through this list before any real school uses the system. Each item is either enforced by the code (the server refuses to start) or is a step only you can take.

| # | Item | Enforced by code? |
|---|---|---|
| 1 | `APP_ENV=production`. Production never seeds at startup and never shows the demo block on the sign-in page. | Partly: seeding is skipped |
| 2 | `JWT_SECRET` is a random string of at least 32 characters (for example `openssl rand -hex 32`) and is not the development key. | **Yes**: refuses to start |
| 3 | Every seed password is set: `SUPER_ADMIN_PASSWORD`, `SCHOOL_ADMIN_PASSWORD`, `SLICE1_TEACHER_PASSWORD`, `STUDENT_PASSWORD`, `OTHER_TEACHER_PASSWORD`. None may be a known development password (`super123`, `principal123`, `physics123`, `student123`). | **Yes**: refuses to start |
| 4 | No account in the database still verifies against a known development password. This catches a database that was seeded in development and then deployed. | **Yes**: refuses to start |
| 5 | `DATABASE_URL` points at the production database. Postgres 16 is verified: the full suite passes on both Postgres and SQLite (R-19, closed; see `docs/DEPLOYMENT.md` §10.1). | No |
| 6 | `APP_BASE_URL` is the public address of the site. Invite and reset links are built from it. | No |
| 7 | `MAIL_ADAPTER=smtp` with `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` and `SMTP_TLS`. SMTP has not been tested against a live server (owner item). | No |
| 8 | `AI_PROVIDER`, `AI_MODEL`, `AI_JUDGE_MODEL`, `AI_BASE_URL`, `AI_TIMEOUT_SECONDS`, `AI_TEMPERATURE`, `AI_DEDUPE_THRESHOLD`: set only if you attach a real model. See `docs/PROVIDER_SETUP.md`. | No |
| 9 | `TIER_B_DISCLAIMER_VERSION` (default `1.0`) is the version schools must accept before Tier B stays enabled. Changing the disclaimer text requires a new version. Set it to the version counsel approves. | No |
| 10 | Optional tuning: `JWT_EXPIRE_MINUTES`, `INVITE_EXPIRE_HOURS`. | No |
| 11 | Never run `scripts/reset_dev_db.sh` on a production host. It refuses when `APP_ENV=production` or when port 8000 is in use, and it only ever writes to the development database. | **Yes**: the script refuses |
| 12 | Change the seed passwords after the first deploy if the seed accounts are kept, and rotate any password that has appeared in a shared document, chat or screenshot. | No |

**Change these before any deployment.** The seed accounts and their development passwords are public, because they are written in this README and in the source. Treat them as known to anyone.

### Walk the Slice 6 flow (5 minutes)

1. Sign in as **Teacher** → **AI Drafts**.
2. Read the banner: it names the provider and judge, and says plainly whether a real
   language model is answering. Out of the box it is the **offline deterministic
   provider** — no key, no network — and the screen says so rather than letting you
   assume.
3. Click **use the sample passage**, or paste a section of your own chapter (or upload
   the PDF). Then **Generate drafts →**.
4. The run report tells you what it asked for, what it produced, what it kept, and —
   importantly — **what it rejected and why**. Rejections are never silent.
5. Each draft shows its options with the key marked, the **judge's** verdict, the
   **sentence in your text it came from**, and how similar it is to the nearest question
   you already have. **Approve** it, or **Discard** it.
6. Approve a few, then generate again from the same passage: the pipeline refuses to
   re-issue questions you already hold, and shows you the duplicates it threw away.
7. Generate a paper. Approved items can now be drawn, and any paper containing one says
   so in the footer of every page and in full on the About page.

### Walk the Slice 5 flow (5 minutes)

1. Sign in as **Teacher** → **Generate** a paper → you land on **Paper Preview**.
2. The **Variants A–Z** panel is at the top. Choose *How many more?* → **Generate variants**. The base becomes **Variant A** and the new papers are lettered **B, C, D…**
3. Read the panel honestly: each chip says how many of its questions are unique to it (`Variant B · 27/39 own`), and where a chip says fewer, the amber box lists **which questions are shared and with which letters** — with the reason (the bank ran out) and what to do about it.
4. Click any chip to open that paper. `VARIANT B` is printed on its cover, and the preview header carries the same badge.
5. From that page download all three: **⬇ Download PDF** (print), **⬇ DOCX** (the editable copy for the school office), **⬇ QTI** (imports into Moodle/Canvas with the key attached).

### Walk the Slice 3 + 4 flow (10 minutes, no email server needed)

1. Sign in as **Teacher** → **Question Bank**. The **Bloom meter** at the top compares the bank against the board's own prescribed cognitive mix (BISE Attock ToS Table 2) and says where it drifts.
2. **Import** → *Download the CSV template* → fill it in (or edit the sample) → upload. You get a **column-mapping step**, then a **row-by-row preview** with per-row errors. Break a row deliberately and watch it be refused; fix it and press **Confirm import**. Imported rows appear in the bank badged `[Teacher-imported · Demo School]` and are **invisible to the other school's teacher**.
3. Back in the bank: **New question** → author one, tag it to an SLO → it appears as `[Authored]`. Try **Edit** on a shared-bank row: you are told to duplicate it instead — do that, and note the copy keeps the original licence.
4. **Report a problem** on any question. It disappears from the pool for new papers and appears in the review queue.
5. Sign in as **School admin** → **Review**. Your flag is there with the question, the reporter's note and a near-duplicate scan. **Fix and approve**, **Keep as is**, or **Archive** — each says what it does.
6. Visit `/licenses` (no sign-in needed) — that page is what every generated PDF links to from its About page.
7. As **School admin** → **School** → the **Tier B panel**: read the versioned disclaimer, tick the acknowledgement, *Enable Tier B question pool*. Then generate a paper and check the last page.

`docs/evidence/slice-02-*.png`, `slice-03-*.png` and `slice-04-*.png` are these walks, captured from a real browser by `scripts/evidence_slice2.py`, `evidence_slice3.py` and `evidence_slice4.py`.

**Run the tests**
```bash
# one-time setup: pip install -r requirements.txt -r requirements-dev.txt
cd backend && python3 -m pytest tests/ -q --ignore-glob='tests/test_ui_*'   # non-UI suite (291 passed, 1 skipped on SQLite)
cd frontend && npx tsc --noEmit                # TypeScript strict
```

**Apply the database migrations** (fresh installs get the schema from `create_all`; existing installs migrate)
```bash
cd backend && alembic upgrade head             # 0001 → 0007
alembic downgrade 0001_slice1_baseline         # and back again (also tested)
alembic stamp head                             # only for a DB created by create_all
```

---

## 2. What the app does

```
/login ──► /super        (SuperAdmin)   create schools, invite first admin
       ├──► /admin        (SchoolAdmin)  invite teachers, invitations, audit, Tier B panel
       │              └──► /admin/review ………………… the flag review queue
       └──► /teacher      (Teacher/Student) ↳ /question-bank ──► /question-bank/import
                                          ↳ configure → Generate → /paper/[id]
                                              → PDF · DOCX · QTI · variants A–Z
                    /licenses  public licence record (no sign-in)
                    /invite/<token>  public sign-up for an invited person
```

**The PDF** is shaped like a real BISE paper. In order: **cover header** (school name, roll-no/name fields, instructions, *Theory 60 · Practical 15 marks — assessed separately*) → **Section A** — 12 MCQs, 1 mark each, bilingual Urdu/English with Nastaliq RTL → **Section B** — three printed sub-questions **Q.2 / Q.3 / Q.4**, each *"attempt any 5 of 8"* from a fixed chapter group, 2 marks each = 30 → **Section C** — **Q.5 / Q.6 / Q.7**, one per chapter group, attempt any two, 9 marks each = 18 → **OMR bubble sheet** → **answer key** → **"About This Paper — Sources & Licences"**, which states the data sources used, the Tier B pool's state for that school, and links to `/licenses`. Every page carries the attributed footer.

---

## 3. Every file created

**Backend — `backend/`**
```
app/main.py                      FastAPI app, CORS, lifespan seeding, router registration by privilege level
app/config.py                    settings (DB url, JWT, demo accounts, invite expiry, mail adapter, Tier B disclaimer)
app/database.py                  SQLAlchemy engine / session / Base
app/models.py                    School, User, Invitation, AuditLog, TierBConsent, TierBUsage,
                                 Question, QuestionOption, SLO, question_slos, QuestionFlag,
                                 BoardPattern, PatternSection, PatternBasket, Paper, PaperSection, PaperQuestion
app/schemas.py                   Pydantic v2 contracts (auth, invites, questions, import, flags, Bloom, SLO)
app/security.py                  bcrypt + JWT (role + school_id re-verified per request)
                                 + require_super_admin / require_school_admin / require_teacher / require_member
app/tenancy.py                   TenantScope — the tenant guard; cannot be built for a SuperAdmin
app/repository.py                the read/write gate: QuestionRepository (list, candidates, create, update,
                                 archive, restore, duplicate, flag, similar, bloom, slo_coverage),
                                 PaperRepository, PatternRepository, SchoolRepository
app/provenance.py                THE badge vocabulary — one module, so UI and PDF cannot drift
app/licensing.py                 the licence registry builder (sources.json facts + live DB counts)
app/imports.py                   CSV/XLSX reader, column-mapping suggester, row validator, CSV template
app/invitations.py               token lifecycle (hashed at rest, one-time display, regenerate, revoke) + audit
app/mailer.py                    send_invite adapter: LogOnly (sandbox) | SMTP (production)
app/seed.py                      idempotent seeding: 2 schools, 6 accounts, Tier A, Tier B, SLOs, bank, 3 patterns
app/generator.py                 constraint-aware paper generator (seeded) + Tier B usage marking
app/routers/auth.py              POST /api/auth/login, GET /api/auth/me
app/routers/questions.py         list/filters, chapters, bloom, slos, slo-coverage, CRUD, flag, similar
app/routers/imports.py           /api/questions/import/{template,fields,preview,commit,recent}
app/routers/review.py            /api/admin/flags*, the review queue and its three resolutions
app/routers/licenses.py          /api/licenses[/{key}]  — public, no auth
app/routers/tier_b.py            /api/admin/tier-b*, /api/admin/sources
app/routers/papers.py            patterns, generate, papers, and the three downloads
                                 (/pdf, /docx, /qti) + variants: GET/POST /api/papers/{id}/variants
app/routers/school_admin.py      /api/admin/*   — one school: summary, staff, invitations, audit
app/routers/super_admin.py       /api/super/*   — platform: schools, first-admin invites, stats, audit
app/ai/base.py                   the provider contract: `complete(system, user) -> str`.
                                 That is the whole interface — implement it and you are
                                 a provider. Plus the strict JSON parser that never
                                 invents a field to make a bad answer fit
app/ai/providers.py              OfflineProvider (deterministic, no network, labelled
                                 "not a language model"), OfflineJudge (grounding +
                                 self-containment + ambiguity checks), and one
                                 OpenAI-compatible adapter covering OpenAI, Gemini's
                                 gateway, Groq, Together and self-hosted Ollama/vLLM
app/ai/grounding.py              chunk → retrieve → check. Lexical (no vector store),
                                 so it is exact, reproducible and inspectable
app/ai/validation.py             gate 1 (shape) and gate 2 (the judge), plus the dedupe
                                 scorer shared with the bank's own duplicate scan
app/ai/pipeline.py               ground → generate → validate → judge → dedupe → land
                                 as drafts. Records every rejection with its reason
app/routers/ai.py                /api/ai/* — generate, upload, the draft queue,
                                 approve, reject, and the run history
app/export/obligations.py        THE licence duties, written once — attribution, source table,
                                 Tier B state, /licenses link; consumed by all three renderers
app/export/docx.py               editable .docx: same obligations, real Word footer, Urdu runs
app/export/qti.py                QTI 2.1 package (imsmanifest + test + one item per question
                                 + ATTRIBUTION.txt); MCQs auto-markable, prose deliberately not
app/pdf/renderer.py              WeasyPrint renderer (consumes app/export/obligations.py)
app/pdf/templates/paper.html     the whole print layout (cover, sections, OMR, key, about)
app/pdf/fonts/                   Noto Nastaliq Urdu + Noto Naskh Arabic (static instances)
alembic.ini · migrations/versions/  0001 Slice 1 → 0002 multi-tenancy → 0003 Tier B + baskets
                                    → 0004 import fields → 0005 review + SLOs
                                    → 0006 paper variants + chapter filter
                                    → 0007 AI generation + draft gate
seed_data/tier_a_seed.json       50 Tier A MCQs with the six provenance fields
seed_data/tier_b_seed.json       12 quarantined third-party MCQs (all upstream Ustad 360)
seed_data/slos_physics9.json     36 authored Physics 9 SLOs + the board's cognitive-mix reference
seed_data/authored_questions.json 61 authored short + 26 authored long (Tier C)
seed_data/patterns.json          three patterns, each with scheme-status + citation metadata
seed_data/sources.json           the licence registry (10 sources + 2 documented exclusions)
app/append_only.py               the ONE definition of the audit-table guard: BEFORE
                                 UPDATE/DELETE triggers, installed by the migration and
                                 by create_all() so dev and prod cannot diverge (R-48)
app/routers/takedown.py          POST /api/super/sources/{id}/purge + /reinstate,
                                 GET /api/super/purges — see docs/TAKEDOWN.md §4
migrations/versions/0008_takedown.py  source_purges + the soft-delete columns + the
                                 append-only triggers, upgrade and downgrade tested
tests/                           176 tests across test_slice1, test_slice2_tenancy,
                                 test_slice3_import, test_slice4_crud, test_slice5_variants,
                                 test_slice5_export, test_slice6_ai, test_tier_b,
                                 test_migrations, test_export_obligations_single_source,
                                 test_takedown_end_to_end
requirements.txt · requirements-dev.txt · run.sh
```

**Frontend — `frontend/`**
```
app/layout.tsx                   root layout
app/page.tsx                     redirects to /login
app/globals.css                  Tailwind + Nastaliq/Naskh @font-face
app/login/page.tsx               one form, four roles (server decides where you land)
app/super/page.tsx               platform: create school, one-time invite link, schools table
app/super/schools/[id]/page.tsx  one school's accounts + invitations (no content, deliberately)
app/admin/page.tsx               school: summary, invitations, people, audit, Tier B panel
app/admin/review/page.tsx        the flag review queue
app/invite/[token]/page.tsx      public sign-up: who the invite is for, then name + password
app/teacher/page.tsx             alias of /dashboard (kept for old links)
app/dashboard/page.tsx           bank counts, pattern cards with scheme status + citation,
                                 generate controls, and the school's papers (newest first)
app/question-bank/page.tsx       bank + filters + Bloom meter + CRUD actions + report
app/ai/page.tsx                  generate from pasted text or PDF; the run report with
                                 its rejections; the approval queue with the judge's
                                 verdict, the source sentence and the duplicate score
app/question-bank/import/page.tsx  upload → map columns → check rows → confirm
app/paper/[id]/page.tsx          live preview + variants panel + show/hide answers
                                 + Download PDF · DOCX · QTI + variant badge
app/licenses/page.tsx            public licence record
components/nav.tsx               role-aware header
components/badge.tsx             the single renderer for the badge vocabulary
components/question-editor.tsx   create / edit / duplicate, with Bloom + SLO tagging
components/flag-dialog.tsx       report a problem
lib/api.ts · lib/session.ts · lib/types.ts · lib/text.ts
next.config.js                   /api/* rewrite → BACKEND_URL  ← makes the preview work
public/fonts/                    same two fonts for browser rendering
scripts/evidence_slice2.py       reproduces the Slice 2 walkthrough and writes the screenshots
scripts/evidence_slice3.py       …the Slice 3 walkthrough
scripts/evidence_slice4.py       …the Slice 4 walkthrough
scripts/evidence_slice5.py       …the Slice 5 walkthrough (also writes the sample DOCX/QTI)
scripts/evidence_slice6.py       …the Slice 6 walkthrough (generate → reject → approve →
                                 print, plus the dedupe proof on a second run)
```

**Scripts, data and docs**
```
scripts/build_seed.py            extracts the Tier A slice (50 rows + chapter heuristic + the
                                 DEFECTIVE_ROWS blocklist) and, with `--tier-b`, the quarantined
                                 Tier B slice — the mode prints a diff of its ids against the
                                 committed slice and writes to a `.candidate.json` unless --write
scripts/fetch_chromium_libs.py   unpacks the browser's system libraries without root (see Deviations §6.8)
data/raw/biseatd/                PRIMARY SOURCE: BISE Attock Physics-9 model paper, TOS, marking scheme
data/raw/urdummlu_full.json      the upstream UrduMMLU pool (14 MB, CC-BY-4.0) — both seed
                                 extractors read from here; sha256 recorded in each seed file
data/processed/urdummlu_tier_a_board_sourced.csv   1,691 board-sourced rows (full Tier A pool)
data/processed/ATTRIBUTION.md    attribution text for the committed slice
docs/evidence/slice-01-sample-v2.pdf          the sample paper (9 pages)
docs/evidence/slice-03-sample-with-imported-questions.pdf
docs/evidence/slice-05-variant-B.pdf · slice-05-paper-B.docx · slice-05-paper-B.qti.zip
                                 the same variant in all three formats — open them side by side
docs/evidence/slice-06-paper-with-ai-item.pdf
                                 a real paper containing an approved AI item, disclosing
                                 it on every page footer and on the About page
docs/evidence/slice-02/03/04-*.png            the three browser walkthroughs
docs/evidence/official-patterns/              text + page images extracted from the board PDFs
DATA_SOURCES.md · RISK_REGISTER.md · README.md · docs/*
```

---

## 4. Seeded items: what is in the bank, and under which licence

| Tier | What | Count | Badge in the UI | Licence / provenance |
|---|---|---|---|---|
| **A** | UrduMMLU **board-sourced** Urdu MCQs (FBISE paper references) | **50** | `Board past paper · FBISE` + `CC-BY-4.0 · MBZUAI/UrduMMLU` | CC-BY-4.0 on the dataset; publicly-released board papers for the text |
| **B** | Third-party MCQ-site rows — **quarantined, opt-in per school** | **12** | `Quarantined · third-party` | No licence granted to us. Visible only to a school that accepts the Tier B disclaimer |
| **C** | **Authored** short & long questions, English medium | **87** (61 short + 26 long) | `Authored` | `original` — our own work |
| **SLO** | Physics 9 student learning outcomes | **36** | `Authored` | Authored set, aligned to the board's chapter list and cognitive split |
| **imports** | Whatever a school uploads | 0 at seed | `Teacher-imported · <school>` | School-owned; private to that school |

Total seeded content at first boot: **137 questions + 36 SLOs**. Content rows are seeded GLOBAL (`school_id IS NULL`) — the board bank is shared, exactly as the seed strategy intends. Teacher-imported and teacher-authored rows are school-private, and papers are never shared.

---

## 5. Verification performed

| Check | Result |
|---|---|
| Backend test suite | ✅ **176 passed** — Slice 1 (25), Slice 2 tenancy (14), Slice 3 import/badges/licences (12), Slice 4 CRUD/review (22), Slice 5 variants (18), Slice 5 export (15), **Slice 6 AI (27)**, Tier B (12), migrations (7), obligations single-source (14), **Slice 2.5 takedown (10)** |
| **The public licence record tells the truth about what we hold** | ✅ `/api/licenses` counts are derived from the **rows**, not from the registry's display names. They used to be the latter, so `fbise` reported **0** for a source we hold 50 questions from. `test_licenses_endpoint_is_public_and_complete` now asserts 50 / 12 / 62 for FBISE, Ustad 360 and the dataset, 12 of the 62 quarantined, and **0 for the six sites we genuinely hold nothing from** — a zero that is a fact rather than a bug |
| **A source can be purged without destroying anyone's work** | ✅ `tests/test_takedown_end_to_end.py` walks the real flow: import a question from a named source → generate a paper → dry run (question listed, paper listed, nothing changed) → purge (question leaves the bank, the paper still returns 200, PDF/DOCX/QTI each print the withdrawal notice and **not** the question, options or model answer) → reinstate (question back with its original status, paper exports normally again) |
| **A purged question cannot be drawn again** | ✅ after the purge the same two-chapter pattern that previously succeeded returns **422** naming the shortfall, and a wider paper draws without it |
| **The AI disclosure test is deterministic** | ✅ `_paper_containing_an_ai_item` used to let the server pick the seed, so the whole disclosure test was a coin flip (it failed **2 of 7** full-suite runs). It now draws from a fixed seed sequence, so the same draw happens every time: **7 of 7** full-suite runs green |
| **The audit table is append-only in the database** | ✅ `BEFORE UPDATE`/`BEFORE DELETE` triggers on `source_purges` **and** `audit_log`; `test_append_only_tables_reject_update_and_delete_at_the_database_level` issues raw SQL, so an ORM-only guard would not make it pass (**R-48**) |
| **Cross-tenant isolation** | ✅ Teacher A generates a paper; Teacher B — same role, different school — gets **404** on the paper, its PDF and its questions, and never sees it in a list. Slice 3 adds teacher-imported rows to the same test; Slice 4 adds edit/delete/duplicate/flag all returning 404 across tenants |
| Tenant guard is structural, not convention | ✅ `TenantScope` is a **required first argument** of every repository method; `TenantScope.of()` raises for a SuperAdmin |
| **A flagged question stops being printed** | ✅ `QuestionRepository.candidates()` excludes ids with an open flag; resolving `kept` puts it back; `fixed` can carry the correction; `archived` soft-deletes |
| **Variants really differ, and when they can't, they say so** | ✅ same pattern, same marks, same section shape; a closed-arithmetic probe (5 papers × 4 MCQs against exactly 20 questions) produces **zero** shared items; against the real bank the family reports every shared question by code and letter, and the UI explains why |
| **A–Z is a hard ceiling** | ✅ the 26th paper fills the alphabet, the 27th returns **409** naming the limit; the family is listed in letter order and letters are never reused, even when the request comes from a variant rather than the base |
| **The variant letter is on the paper** | ✅ `VARIANT B` is asserted in the PDF cover text, in the DOCX body, and in the QTI manifest |
| **Every export carries every obligation** | ✅ one module (`app/export/obligations.py`) feeds all three renderers; tests assert the dataset name, the licence, the verbatim footer string and the `/licenses` link in the DOCX body **and** footer, in the QTI `ATTRIBUTION.txt`, in the LOM metadata and in each item's `qtimetadata` |
| **An LMS cannot mark prose** | ✅ MCQ items carry `<correctResponse>` + `match_correct`; written items carry the model answer as a grader reference and **no** `responseProcessing`; MCQ options are not shuffled, so the printed key stays true |
| **Exports are tenant-scoped** | ✅ PDF, DOCX and QTI each return **404** across schools, **403** for a Student, **401** without a token |
| **An unreviewed AI question cannot reach a paper** | ✅ generated items land as `status='draft'`; the repository's single visibility gate excludes them from the bank and from every draw. Verified four ways: not in `/api/questions`, not on a freshly generated paper, visible only via `/api/ai/drafts`, and gone from the queue once approved. There is no flag to turn it off |
| **The judge discriminates** | ✅ accepts a grounded question; rejects an invented answer (0% of its terms in the passage), options that say the same thing ("acceleration" / "the acceleration"), and questions needing context the passage does not give. A judge that always says yes would make every other gate decorative |
| **Dedupe is closed-form** | ✅ generate → approve → generate the same passage again: the item is refused as a duplicate of the bank, with the reason shown |
| **A paper with AI items does not look like a board paper** | ✅ footer clause on **every page**, a full paragraph on the About page saying they are *not board questions*, and a permanent `[AI-generated]` badge on the item — asserted in PDF, DOCX and QTI |
| **Rejections are never silent** | ✅ every dropped item is recorded on the run with its reasons, and the UI lists them. "I asked for five and got three" has a visible answer |
| **The provider is not oversold** | ✅ the offline provider is labelled "not a language model" in its own note, in an amber banner, and in `is_real_model` on every run row |
| **Drafts are tenant-scoped** | ✅ another school gets **404** on list, approve and reject — never 403 |
| **Editing cannot licence-wash a row** | ✅ provenance fields are absent from `QuestionUpdate`; a duplicate keeps `license`, `source_dataset`, `attribution_text` and records `derived_from_id` |
| **Nothing is imported before confirmation** | ✅ `preview` writes nothing; `commit` without `confirm` is a 400; a commit containing one invalid row inserts **nothing** (asserted) |
| **Tier B fails closed** | ✅ a disclaimer version bump switches Tier B off until re-accepted; students never see it; another school's teacher never sees it; every use is logged in `tier_b_usage` |
| PDF carries every obligation | ✅ `/licenses` link + attribution + Tier B pool state on the About page; `TB` markers on third-party items |
| Migration chain | ✅ `0001 → 0005` upgrade, downgrade back to `0001` and re-upgrade; schema parity with the models checked column-by-column |
| TypeScript | ✅ `tsc --noEmit` clean, `strict: true` |
| PDF | ✅ 9 pages, theory 60 + "Practical 15 marks", attribution footer on every page, About/answer-key/OMR present, zero stray carets |

---

## 6. Deviations, caveats and things to look at

1. **SQLite instead of Docker/Postgres in the sandbox.** Docker is not available here. `DATABASE_URL` is config-driven and the Alembic revisions are dialect-neutral, so deployment is a compose file plus `alembic upgrade head`.
2. **Alembic is wired** (`alembic.ini` + `migrations/`) with five revisions; upgrade *and* downgrade are tested. Fresh sandbox installs still use `create_all` for speed — production should use `alembic upgrade head` only. SQLite cannot add a foreign key to an existing table, so migration `0005` creates the two `questions` foreign keys on PostgreSQL and skips them on SQLite (documented in the revision).
3. **JWT secret is a dev default** (`slice1-dev-secret-do-not-use-in-production`). Logged as **R-20** — must be replaced before any deployment.
4. **The invitation email adapter defaults to `log`** (`MAIL_ADAPTER=log|smtp`). Logged as **R-27** — a deployment checklist item.
5. **Chapter assignment for Tier A rows is a keyword heuristic** (29/50 matched; the rest balanced). **R-15**; the SLO set now exists, so the mapping table (D-04) is the next step.
6. **The SLO set is ours, not the board's.** The BISE Attock Table of Specifications states the paper draws on **120 SLOs but does not list them**; the documents are text-flat (only the phrase "Total SLOs (120)"). We therefore ship **36 authored SLOs** labelled `PaperDesk authored` and aligned to the board's chapter list and its Table 2 cognitive split — we do not claim provenance we cannot show. Replacing them with a board list is a data swap, not a code change.
7. **Long questions are single-part in the bank.** The board prints **(a) theory 4 + (b) numerical 5**; ours are one part, so the paper asks for "detailed answers with necessary working" rather than promising a structure it cannot fill. Logged as **D-03**.
8. **The browser-based evidence scripts need the browser's system libraries installed without root.** `scripts/fetch_chromium_libs.py` resolves the exact `.deb` filenames from the Ubuntu **noble** package index (the current `pool/` listing ships glibc-2.43 builds that this image cannot load), unpacks them under `~/.local/chromium-libs`, and the evidence script sets `LD_LIBRARY_PATH` before launching Playwright. Run it once after `playwright install chromium`.
9. **`docs/TAKEDOWN.md` was logged for Slice 2 and stayed unwritten for four slices** — during which the risk register still described the takedown procedure as "ready" and claimed source-level archival was "one command". It was written in Phase 2 (2026-10-08) and **the gap it exposed was closed in Slice 2.5**: the purge endpoint now exists (§4 of that document), and the register rows that overstated it (**R-13**, **R-47**) are corrected.
10. **QTI is exported as 2.1, not 3.0.** 2.1 is what Moodle 4.x, Canvas and Blackboard import *today*; 3.0 is better specified but not yet routine in the tools these schools run. Shipping a package nobody can import would be worse than converging later — logged as **D-08**.
11. **The DOCX footer is removable by hand.** That is the price of an editable export, and I chose it deliberately (logged as **R-36**): the alternative is a school that retypes the paper and loses the provenance entirely. The obligations are stated in the body too, and the licence link travels with the file.
12. **Variants differ in *which questions*, not in the order of options within a question.** Option shuffling interacts with the printed answer key (the key is printed per paper, so the letter has to travel with it) — logged as **D-07** rather than done as a side effect.
13. **The generator's `chapters` filter now actually works.** It was accepted by the API since Slice 1 and silently ignored; variants needed it to be real, so it restricts every section and is persisted on the paper (`chapter_filter`) so a variant draws from the same pool its base did. Where a filter empties a chapter group the draw **fails loudly (422)** rather than quietly printing a Q.B that is no longer about chapters 4–6.
14. **The PDF's About This Paper page had drifted, and Slice 6 caught it.** Slice 5 centralised the licence *facts* in `app/export/obligations.py`, but the Jinja template kept its own copy of the *prose*. When AI content introduced a fourth provenance case, the DOCX and QTI disclosed it while the PDF went on saying *"All items are original, authored works"* — untrue, on the page a parent or regulator reads. The template now renders the shared paragraphs. Logged as **R-41**: it is the exact divergence the Slice 5 report predicted, arriving one slice later.
15. **Generation is English-only.** The offline provider works by cloze over English prose and no Urdu model is wired, so generated items carry `language='en'` and a teacher translates. Bilingual generation is **D-10** — it needs a model that writes exam Urdu reliably, which is procurement before it is code.
16. **A purge does not rewrite history, and that is a decision worth stating.** After a purge the About This Paper page still lists the source the paper drew from — the table is the historical record of the paper, and dropping the row would make that page less true, not more. What disappears is the **text**: the stem, the options and the model answer are replaced by a notice in all three formats. The notice is one string in `app/export/obligations.py`, so the PDF, DOCX and QTI cannot word it differently (the R-41 lesson applied on the way in, not after the fact).
17. **`/licenses` was reporting a count of zero for sources we hold questions from, and the fix is now test-locked.** `licensing.registry()` looked counts up by the registry's display name (`"FBISE — Federal Board past papers"`) while the question rows store `upstream_source_name = "FBISE"` — so only the two sources whose registry name happened to match exactly were ever right. Counts are now derived from the stored values via one shared matcher (`licensing.belongs_to`), which the takedown router uses too, so "what we told the public we hold" and "what a purge can remove" cannot drift apart. Found while writing the takedown tests; fixed in Slice 2.5 because a public page showing wrong counts is worse than no page.
18. **Export tracking is a timestamp, not a counter.** `papers.last_exported_at` is set the first time any format is downloaded, which lets a dry run answer "has any of this already gone out?" — the question a rights-holder actually asks. It deliberately does not claim to count downloads, because it cannot see a teacher printing a PDF twice.
19. **The takedown endpoints have no UI, and that is a real operational dependency.** There is no screen, button or admin panel row for a purge. Honouring a request means a SuperAdmin calling `POST /api/super/sources/{id}/purge` with curl, using the commands in `docs/TAKEDOWN.md` §4. This is stated up front in that document rather than left to be discovered at the worst possible moment, and the UI is logged as **D-12**. The safety lives in the server — dry run by default, reason and requester required, manifest confirmation — so the missing screen makes the procedure slower, not unsafe.

### 6.25 Slice 2.5 in one page — the takedown mechanism

**This slice exists because the documentation lied.** For four slices the risk register
described the takedown procedure as "ready" and said source-level archival was "one
command". Neither was true: `docs/TAKEDOWN.md` did not exist, and the only source-level
route was a read-only listing. The commitment was public; the mechanism was not. That is
**R-47**, and it is the reason this slice happened before anything new was built.

**Two endpoints, dry run first.**

```
POST /api/super/sources/{source_id}/purge        # dry_run defaults to TRUE
POST /api/super/sources/{source_id}/reinstate
GET  /api/super/purges                           # the audit trail
```

`{source_id}` resolves against the licence registry first (by key *or* by name — a
rights-holder is not going to quote our JSON back at us) and then against any source
string we actually hold, so a school's imported bank is actionable even though no
registry file mentions it. An identifier that matches nothing is a **404**, never a
successful removal of nothing.

**What a purge does — and what it refuses to do.**

| | |
|---|---|
| The question row | **never deleted** — `purged_at` / `purged_by` / `purge_reason` / `purge_requester` are set, and the single visibility gate in `QuestionRepository.visible_to` takes it out of the bank and out of every future draw |
| `status` and `tier` | **not overwritten**, so reinstating is an exact undo rather than a guess |
| The teacher's paper | **never deleted** — each `paper_questions` slot is marked `source_removed_at` with the `purge_id` that marked it |
| The next export | the stem, the options and the **model answer** are replaced by one notice, in the PDF, the DOCX and the QTI package. The notice is a single string in `app/export/obligations.py`, so the three formats cannot word it differently |
| The generator | cannot see it — a two-chapter paper that previously drew it now returns **422** naming the shortfall |
| `/licenses` | stops counting it, because going on claiming to hold material we were asked to remove is worse than the gap it leaves |

The answer key is the point of that fourth row. It is exactly where withdrawn content
leaks back out — the question is gone from page 3, and the model answer is still on
page 8.

**Every call is logged, including the dry runs**, in `source_purges`, with the actor,
the reason, the requester, the counts and a **manifest hash** over the canonical set of
question and paper ids. A dry run and the purge that confirms it hash the same, which is
what turns "I removed what I previewed" from a belief into a checkable fact — pass
`confirm_manifest_hash` and a stale set is refused with a 409.

**The audit table is append-only in the database, not by convention.** Migration
`0008_takedown` installs `BEFORE UPDATE` and `BEFORE DELETE` triggers on `source_purges`
**and** `audit_log`; the DDL is generated once in `app/append_only.py` and installed by
both the migration and `create_all()`, so a development database is guarded exactly like
a migrated one. The test issues raw SQL, so a guard that only lived in the ORM would not
make it pass (**R-48**). Honest limitation: SQLite and PostgreSQL offer row-level
triggers only, so the guard fires on rows that exist — it protects the record, not an
empty table.

**Deliberately not built:** bulk purging across sources (one call, one source — a
mistyped compound request should not remove three times as much), email to the requester
(needs SMTP, which is configured but unused), and a public takedown form. All three are
listed in `TAKEDOWN.md` §4.6 rather than left as silent omissions.

### 6.00 Slice 6 in one page — AI generation, and why approval is structural

**The gate is where nobody can forget it.** A generated item is written with
`status='draft'`, and `QuestionRepository.visible_to` — the single gate every read in the
app already passes — excludes drafts. It follows, without any caller having to remember,
that a draft cannot appear in the question bank, cannot be drawn by the generator, and
cannot reach a PDF, DOCX or QTI. The one deliberate exception is the review queue.
There is no configuration that relaxes this, because the alternative is an unreviewed
model output on a real exam paper.

**Generation is grounded, because an ungrounded question is the dangerous kind.** A model
asked cold produces fluent, plausible questions about topics not in the chapter. So the
text you supply is chunked, the chunk matching your topic is retrieved, and the model is
given that passage and told to work from nothing else. The judge then checks the answer's
terms actually appear in the passage *and* that the question itself is supported — a model
asked "is this grounded?" will sometimes bless its own output; an arithmetic overlap check
will not.

**Three independent gates, then a human.** Shape (four options, exactly one correct), worth
having (the judge, a *different* provider instance), and novelty (dedupe against the bank,
using the same measure the app already uses for its own duplicate scan). Only then does it
become a draft, and only then does a teacher decide.

**Rejection is recorded, not swallowed.** Every item that fails a gate is stored on the run
with its reasons, and the UI shows them. A run that keeps nothing is a legitimate result and
says so — it is distinguished from a genuine failure, and never padded out.

**The provider is abstracted because the choice is not ours to lock in.** The whole contract
is `complete(system, user) -> str`. Two providers ship: a deterministic offline one (no
network, no key, reproducible, and *labelled* as not a language model) and an
OpenAI-compatible adapter that covers OpenAI, Gemini's gateway, Groq, Together and a school's
own Ollama/vLLM by base URL alone.

**Two deliberate refusals.** Generating from a topic with no passage is refused — with
nothing to ground against, the model would be inventing questions about a chapter it never
read. And a scanned, image-only PDF is refused rather than guessed at.

### 6.0 Slice 5 in one page — how variants work, and what they promise

**A variant is a second draw from the same blueprint, not a reshuffle.** Same pattern, same
section marks, same attempt rules; a different set of questions wherever the bank allows. If
it were a reshuffle, two students on different letters would be answering the same questions
in a different order — which defeats nothing.

**Disjointness is a preference, not a guarantee — and the difference is measured.** The
generator orders each draw so questions no sibling has used come first; it falls back to
reuse only to cover a quota it cannot otherwise fill, because failing to produce a paper is
worse than reusing a question. What matters is that nobody is misled: the API returns an
overlap report and the UI prints it — *"Variant B: 12 shared — T1-04507, T1-04510, …"* with
the letters that also carry them. A family that is fully separate says so; one that isn't,
says why and what to do about it. Our seeded bank (62 MCQs, 85 short, 29 long) supports
about **two** genuinely disjoint 39-question papers, so the honest answer for a
six-variant family is a visible overlap list — not a promise we can't keep.

**Two endpoints, one family.** `POST /api/papers/{id}/variants {count}` draws more siblings
and returns the **whole family**; `GET` the same path to read it. Calling it on *any* member
— the base or variant F — extends the same family, and the base is promoted to **A** the
first time it gains a sibling, so a paper made before Slice 5 keeps working and prints no
letter until it has one.

**Three formats, one set of obligations.** The PDF is for printing, the DOCX for the school
office that edits and reprints, the QTI 2.1 package for the LMS. All three are rendered from
`app/export/obligations.py`, which is the single place the duties are written: the footer
attribution, the source table, the Tier B pool state, and the link to the public
`/licenses` record. The DOCX footer is a **real Word footer** (it repeats on every page);
the QTI package carries `ATTRIBUTION.txt` plus per-item provenance in `qtimetadata`.

### 6.1 The pattern question — resolved, with a primary source

| Question | Answer |
|---|---|
| Is the BISE Attock SLO document current? | **Partially.** File dates: **Dec 2022** (TOS) and **Feb 2024** (model paper + marking scheme). A genuine board document, but it describes the **SLO model paper**, not the annual scheme, and carries no in-document year. |
| Is the 60-mark split real? | **Yes — and it is the newer one.** Five 2026/27 sources agree on **12 MCQ + 30 short (5 of 8 in each of Q.2–Q.4) + 18 long (2 of 3) = 60**; three name it **ALP \| PECTAA Smart Syllabus**. |
| Which governs the upcoming exam? | **The 60-mark annual scheme.** |
| Practical marks? | **15** (60 + 15 = 75), not 10. |

Three patterns ship, each carrying a status tier, a scheme status and a **clickable citation** — the default `PB-BISE-C9-PHY` (60, `current`), `PB-BISE-C9-PHY-SLO` (65, `superseded`, `verified · official PDF`), and `CUSTOM-C9-PHY-ALT` (51, `house`, labelled *NOT A BOARD SCHEME*). Section marks are **computed** and seeding **raises** if a derived total disagrees with `total_marks`, so a bad row cannot ship silently.

### 6.2 How tenant isolation actually works

1. **One scope object.** `TenantScope` holds `user_id`, `school_id`, `role` and the school's Tier B flag. `TenantScope.of(user)` **raises** for a SuperAdmin.
2. **Scope is a required first argument** of every repository method — there is no overload without one.
3. **`school_id IS NULL` means global** — questions and patterns share; papers never do.
4. **404, not 403, across tenants**, so a response never confirms another school's row exists.
5. **JWT claims are re-verified against the database on every request.**
6. **Students are read-only**: bank 200, everything else 403.

### 6.3 The badge vocabulary (identical in UI and PDF)

`[Authored]` · `[Board past paper · <board> · <year> · <session>]` · `[CC-BY-4.0 · <dataset>]` · `[Teacher-imported · <school>]` · `[AI-generated · unverified]` · `[Quarantined · third-party]` · `[Superseded scheme]`

Every badge carries a tooltip explaining it and, where the item has one, a link to the source. One module (`app/provenance.py`) decides which badge an item wears, so the UI cannot drift from the PDF; a board-sourced item that also travels under a dataset licence carries a **secondary** badge in the same chip row, so no obligation is lost.

---

## 7. Documentation index

| Document | Purpose |
|---|---|
| [`docs/01-research-report.md`](docs/01-research-report.md) | RSP teardown, competitor matrix, board patterns for Punjab/Federal/Sindh/KPK/AJK (9–12), SLO & Bloom research |
| [`docs/02-question-bank-acquisition.md`](docs/02-question-bank-acquisition.md) | Dataset prospecting, robots.txt audit, the PCTB blocker, extraction feasibility |
| [`DATA_SOURCES.md`](DATA_SOURCES.md) | **Normative licence record** — every source, its licence and legal status, §11 reconciling it with `seed_data/sources.json`, plus the re-audit procedure |
| [`docs/03-seed-content-strategy-FINAL.md`](docs/03-seed-content-strategy-FINAL.md) | **Authoritative seed strategy** — legal position, tier rules, code-level enforcement, the confirmed Tier B spec |
| [`RISK_REGISTER.md`](RISK_REGISTER.md) | 45 risks with likelihood, impact, mitigation, owner, status — **R-13** (takedown) and **R-47** (publishing a commitment you cannot keep) are now closed by the mechanism below, **R-48** covers append-only audit tables. Deferred items D-01…D-17: ten are still open (§8 of this README); D-12, D-13, D-16 and D-17 are closed |
| [`docs/03-architecture-and-plan.md`](docs/03-architecture-and-plan.md) | Full target architecture, database schema, API surface, milestone plan |
| [`docs/evidence/`](docs/evidence/) | The PDFs, page renders, browser screenshots for Slices 1–6, and raw audit evidence. **Slice 2.5:** `slice-2_5-paper-before-purge.pdf` vs `slice-2_5-paper-with-withdrawn-content.pdf` (same paper, same 9 pages, 12 MCQs replaced by the withdrawal notice) and the page renders `slice-2_5-page1-withdrawn-notices.png` / `slice-2_5-page9-about-withdrawal.png` |
| [`docs/DEMO.md`](docs/DEMO.md) | **Click-by-click walkthrough of every feature built through Slice 6**, with expected results — use this to verify the product end to end |
| [`docs/PROVIDER_SETUP.md`](docs/PROVIDER_SETUP.md) | What to set (env vars only, no code) when you are ready to attach a real AI model, and which model to use for generator vs judge |
| [`docs/TAKEDOWN.md`](docs/TAKEDOWN.md) | How a rights-holder requests removal; 24h acknowledge / 72h review — **now backed by a real mechanism**: §4 documents the built purge/reinstate endpoints with curl examples, and §4.6 says plainly what was deliberately not built |
| [`docs/LEGAL_REVIEW_BRIEF.md`](docs/LEGAL_REVIEW_BRIEF.md) | Plain-English brief for counsel: what we seed, what we refuse, Tier B, the AI pipeline, and four specific questions. Owner and liability-cap fields left as TODOs |

## 8. Built and deferred inventory

Status as of the end of the recovery turn. The full test gate is 265 passing tests across the backend and the browser suite. Source of truth for risks and deferred items: [`RISK_REGISTER.md`](RISK_REGISTER.md). Final report: [`COMPLETION.md`](COMPLETION.md).

### Built

| Area | What ships |
|---|---|
| Seed bank | 50 Tier A MCQs with provenance fields, 87 authored questions, 3 patterns, 36 SLOs, two demo schools. Tier B is off by default and gated behind a disclaimer version. |
| Auth and tenancy | Sign-in with bcrypt-hashed passwords; every request except sign-in and public config carries a JWT; no auto-login; school-scoped data; invitations with expiry, revoke and regenerate. Production refuses to start on the defaults (§1, production checklist). |
| Environments and reset | Development and production are separated. `scripts/reset_dev_db.sh` backs up `dev.db`, rebuilds it from seed, verifies the counts and writes an audit line. It refuses in production. |
| Question bank | Paginated on the server (25 per page). Filters, Bloom meter and SLO coverage are computed over the whole filtered set. Flagging and the admin review queue (D-01). Near-duplicates are surfaced for a human decision (D-02). Edit, archive and restore. |
| Takedown | Source registry at `/super/sources`; dry run by default; purge only with the dry run's manifest hash; reinstate needs a reason; purge history at `/super/purges`. Withdrawn questions show the owner's notice, not their content. |
| Papers | Generation from patterns and chapter quotas; PDF, DOCX and QTI 2.1 export; variants; revision history with diff and restore. Cognitive (K/U/A) quotas apply only where a published split exists. |
| SLO tags | Heuristic proposals with a decision queue. Tags carry provenance: `board`, `authored` or `inferred`. Inferred tags show an amber badge. Nothing is auto-classified; the 36 ambiguous proposals wait for a human. |
| School certification | A SchoolAdmin can certify an inferred tag for their own school only. The certified tag reads green inside that school and stays inferred elsewhere. Undo is available. Certified tags count as non-inferred in the disclosure. |
| Imports | Template, field list, preview and commit for question imports. |
| AI generation | Generation and upload with a judge step; output lands in a draft queue and nothing reaches the bank without approval. The build ships the offline provider; a real model needs the variables in `docs/PROVIDER_SETUP.md`. |
| Analytics | Admin and school dashboards: summary, audit trail and bank statistics. |
| Browser suite | Playwright tests under `backend/tests/test_ui_*.py`, run through `scripts/run_ui_tests.sh`, which seeds a temporary database and runs the proposal step first. |

### Deferred (open in `RISK_REGISTER.md`)

| ID | Item |
|---|---|
| D-03 | Split long questions into printed (a) theory and (b) numerical parts |
| D-04 | Replace the keyword heuristic with a real SLO and chapter mapping table (needs the official SLO list per chapter) |
| D-06 | Widen the official-PDF verification beyond Physics 9 |
| D-07 | Shuffle MCQ option order per variant |
| D-08 | QTI 3.0 export and a Moodle XML variant |
| D-09 | Dense (embedding) retrieval in place of the lexical scorer |
| D-10 | Bilingual AI generation (Urdu) |
| D-11 | Bulk approval with a spot-check rule for borderline items |
| D-14 | "My School's Questions" tab on the question bank |
| D-15 | Cognitive (K/U/A) spec for `PB-BISE-C9-PHY` and `CUSTOM-C9-PHY-ALT` |

Closed in this build: D-01, D-02, D-05, D-12, D-13, D-16, D-17.
