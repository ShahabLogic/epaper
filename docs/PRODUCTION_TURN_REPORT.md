# Production turn report — 2026-10-11

Scope: take PaperDesk from a development build to something the owner can deploy, and fix the class-policy issues in the
question bank (R-76, R-77, R-80) that the owner asked for in this turn.

## 1. Summary

- **Code and tests:** both database backends pass the full non-UI suite. SQLite: 329 passed, 1 skipped. PostgreSQL 17.11: 329 passed, 1 skipped. The frontend builds cleanly.
- **Question bank:** the migrations for R-77 (options for UrduMMLU drafts) and R-76/R-80 (class policy tags) are applied to `backend/dev.db`. They were run on a copy first, with a verified backup taken beforehand. The 1,410 UrduMMLU drafts now have options, and the 8,073 drafts have policy tags. No approvals were made by the turn.
- **Restore and migration tooling:** `restore_bank.py` (insert-only by default) and `migrate_sqlite_to_neon.sh` are written and demonstrated.
- **Deployment:** `DEPLOY.md` describes both targets. Docker, Vercel, Neon and PostgreSQL 16 are **not verified** here (section 5).
- **Browser:** the review page renders, and the approve gating works as specified (section 4.3). The 50 browser tests pass on their own (section 4.4). Run together with the non-UI tests in one process, nine browser tests fail on this machine. That is open (R-94).

## 2. Phase log

| Phase | Work | Result |
|---|---|---|
| 0 | Backup of `dev.db` (`backend/backups/dev_before_production_20261011-094050.db`, sha256 `6fe8dec3…`), bank, licence and curriculum exports (`backend/exports/*_20261011-094050.*`) | Done |
| 1 | Migration 0020: options for the 1,410 UrduMMLU drafts (R-77). Options written 1,410; needs_review 0 | Done. `dev.db` migrated |
| 1 | Optional guard against rows with no options | Already in place: `to_fields` returns `None` for any row that is not four options with a valid key, and `ingest` counts it as unusable. Checked directly |
| 2–3 | Migration 0021: class-policy tags (R-76, R-80). Pool, needs-passage and us-benchmark tags. Downgrade clears tags, re-upgrade restores them | Done on PostgreSQL and SQLite. `dev.db` migrated |
| 2–3 | Review router: queue, summary, bulk approve, approve gates, bulk class assign | Done with tests |
| 2–3 | Frontend review page: tabs Main, Primary, Needs passage; non-Pakistani exclusion on by default; bulk class assign; per-row reason for us-benchmark | Done. Browser-checked (section 4) |
| 4 | Config and URL handling (`db_url.py`, `startup_guard.py`, production guards, `/api/health`), migration environment, root `.env.example`, `migrate_sqlite_to_neon.sh` | Done. The script was run end to end against `paperdesk_verify`: counts match |
| 5 | `bootstrap.sh`, `run_dev.sh`, `make_bundle.sh`, root `.gitignore`. Fresh-extract test from `/tmp` | Done. Bootstrap passed; the API served `/api/health` with schema head 0021 |
| 6 | `frontend/lib/api.ts` base URL from `NEXT_PUBLIC_API_URL`, including every fetch and every URL builder. `frontend/.env.example`, `frontend/vercel.json`. Clean `npm run build` | Done. Build exit 0 |
| 7 | `docker-compose.prod.yml`: `?sslmode=disable` on the internal database, `BACKEND_URL` for the web service, `LOG_LEVEL`. Stdout logging. Restore tooling copied into the API image | Done in files. **Docker not available: builds and `docker compose config` unverified** |
| 8 | `restore_bank.py` and `restore_bank.sh`. Tested on a fresh migrated PostgreSQL database and a SQLite copy | Done (section 3.3) |
| 9 | Both suites, bundle fresh-extract, `dev.db` hash check | Done. See sections 4 and 6 |
| 10 | `README.md` rewritten (old one archived to `docs/ARCHIVE_README_pre_production.md`), `DEPLOY.md`, `RISK_REGISTER.md` (R-84 to R-93) | Done |

## 3. Question bank

### 3.1 Counts (`backend/dev.db`, head `0021_class_policy_tags`, integrity ok)

| Measure | Before this turn | After |
|---|---|---|
| Questions | 9,653 | 9,653 |
| Options | 7,478 | **13,118** (+5,640 for the 1,410 UrduMMLU drafts) |
| Status: approved / draft / quarantined | 137 / 9,504 / 12 | 137 / 9,504 / 12 (unchanged) |
| Pool: primary (ungraded) | — | 6,222 |
| Needs passage | — | 139 |
| Curriculum scope us-benchmark | — | 1,712 |

Post-migration `dev.db` sha256: `10d2b7c6…`. Migration 0021's downgrade clears 8,073 tag sets, and the re-upgrade restores
them. The downgrade was tested on a copy (`/tmp`, now removed), not on `dev.db`.

### 3.2 Decisions that need the owner's confirmation

1. **us-benchmark scope (R-88), flagged as requested.** The tag is applied to all five Adaption upstreams, not only to
   cais/mmlu: MMLU, ARC, AQuA, CommonsenseQA and the one under review. R-80 names them all as non-Pakistani. Approval of
   a us-benchmark row needs a reason for that row. Bulk approve never takes those rows. **Please confirm this scope.**
2. **UQuAD** stays class 0 with a passage hold (needs passage: 139 rows). **GSM8K** stays class 0 in the Primary
   (ungraded) pool.
3. **`dev.db` was migrated** (0019 to 0021). The production directive asked for R-77 to be fixed in the owner's bank and
   the rule is to back up before any question-touching migration, which was done. Backup and hashes are recorded above.
   If you want `dev.db` left at 0019, restore the Phase 0 backup and say so.
4. **Twelve quarantined Ustad 360 rows** are in the bank export and in `seed_data/tier_b_seed.json` (R-92). They are not
   counted as papers. Decide before any public release whether they stay.

### 3.3 Restore and migration (Phase 8)

Behaviour of `scripts/restore_bank.sh` / `backend/scripts/restore_bank.py`:

- **Default (insert-only):** adds bank rows whose `code` is missing, with their options. Existing rows are untouched.
- **`--replace`:** updates differing rows (each change audited with before and after values) and **archives**, not
  deletes, rows absent from the export. Nothing is hard-deleted. This is a deliberate reading of the rule "archive only":
  the brief asked for `--replace` and for no hard deletes, and archiving satisfies both.
- **Safety:** refuses a schema that is not at head; refuses `backend/dev.db` without `PAPERDESK_ALLOW_DEV_DB_IMPORT=1`;
  refuses a `--replace` that would archive more than 20% of live rows (and more than 50) unless
  `--force-large-archive`, a guard against a truncated file; exports the current bank to `backups/pre-restore-*.json`
  before any write; writes an audit row per run.
- **Tests:** `backend/tests/test_restore_bank.py` (6 tests): insert-only then no-op, replace archives and never deletes,
  dry-run changes nothing, dev.db refusal, format refusal, truncated-file refusal.
- **Demonstrated:** fresh migrated PostgreSQL: dry run predicted 149 inserts and 248 options; the real run wrote them; a
  second run inserted nothing; counts equal dev.db (9,653 / 13,118; 137 / 9,504 / 12; 1,712 us-benchmark). SQLite
  `--replace` on a copy with one changed row and one extra draft: 1 updated, 1 archived, audit rows written.
- **R-84 is covered:** the seeded approvals come back through the export.
- **R-85 is not covered:** the history of the seeded approvals is not recovered; only the restore's own audit rows exist.

Migration from SQLite to Neon: `scripts/migrate_sqlite_to_neon.sh` backs up and checksums the source, checks its
integrity, exports, runs migrations, runs the insert-only restore, and compares counts. It refuses SQLite targets and
exits non-zero on a mismatch. The demonstration against `paperdesk_verify` matched (9,653 / 13,118 / 137 / 9,504 / 12).

## 4. Verification

### 4.1 Backend suites (both exclude the `test_ui_*` browser files)

| Suite | Result | Log |
|---|---|---|
| SQLite | 329 passed, 1 skipped, exit 0 | `docs/evidence/pytest_sqlite_final.log` |
| PostgreSQL 17.11 | 329 passed, 1 skipped, exit 0 | `docs/evidence/pytest_postgres_final.log` |

The earlier PostgreSQL run that failed had its two failures caused by a test fixture that dropped the shared schema. That
fixture now uses a per-test database. Keep `PAPERDESK_TEST_DATABASE_URL` on a throwaway database.

### 4.2 Frontend

- `tsc --noEmit` passed (earlier).
- `npm run build`: exit 0, 21 routes (`docs/evidence/npm_build_production.log`).
- `lib/api.ts`: every request, every download and every URL builder goes through `apiUrl()`. An absolute URL is never prefixed
  twice. The only `fetch` calls are in `lib/api.ts`.

### 4.3 Review page (Phases 2–3), browser

Checked with Chromium against a copy of the bootstrapped database:

- The page loads with no console or page errors.
- Summary cards: pending 9,504; class unknown 8,073; primary 6,222; needs passage 139; non-Pakistani curriculum 1,712.
- Tabs Main, Primary (ungraded) and Needs passage are present. The non-Pakistani exclusion is on by default.
- Row buttons: **Main 25 of 25 Confirm buttons enabled; Primary 0 of 25; Needs passage 0 of 25** (`docs/evidence/phase2_3/review_gating.json`).
- Screenshots: `docs/evidence/phase2_3/super-review-*.png`.

**Correction to my own check:** `review_page_check.py` looked for a button named "Approve". It matched the bulk-approve
button only, so its `approve_disabled` field does not describe the row buttons. The gating result above comes from the
corrected check (`review_gating_check.py`), which counts the row Confirm buttons. The first JSON is kept as evidence and
should not be cited for the row gating.

### 4.4 Browser suite (`scripts/run_ui_tests.sh`)

Three runs, in the order they happened:

| Run | Collected | Result | Log |
|---|---|---|---|
| Whole `tests/` directory through the stack (first attempt) | all | Killed for memory at 18% | (overwritten) |
| Whole `tests/` directory through the stack (second attempt) | all | Hit the 1,700 s limit; first failures at about 84% | (overwritten) |
| Browser files only (`tests/test_ui_*.py`, 8 files) | 50 | **50 passed**, exit 0, 214 s | `docs/evidence/pytest_ui_final.log` |
| Non-UI files followed by the browser files, one process | 80 | **9 failed**, 71 passed, 843 s | `docs/evidence/pytest_ui_combined.log` |

Non-UI suite in the stack's environment, with no servers running: 329 passed, 1 skipped (`docs/evidence/pytest_nonui_stack_env.log`).

The nine failures in the combined run are all browser tests, and all of them assert something about the seeded demo
world or the rendered page: no Urdu content on the page, no shared-content banner, a Nastaliq font that did not load, a
page that timed out, and one `Target crashed` while taking a screenshot. The browser tests pass on their own, so the
application code under test is not the cause as far as this run shows. The likely cause is resource pressure on this
2 GB machine when the non-UI tests run first in the same process, or state left behind in that process. I did not
isolate it. It is logged as R-94. The browser suite must be run on a machine with more memory, and in its own process,
before go-live.

## 5. Not verified (must be checked before go-live)

| Item | Why | Risk |
|---|---|---|
| `backend/Dockerfile`, `frontend/Dockerfile`, `docker compose -f docker-compose.prod.yml config` and image builds | Docker is not available in the sandbox (R-90) | High until built on a Docker host |
| PostgreSQL 16 (the compose pin) | The sandbox runs 17.11 (R-91) | Medium. Run the Postgres suite once on 16 |
| Vercel build and deployment | No account used | Medium |
| Neon connection and the migration script against Neon | No Neon project created | Medium. The script is tested against local PostgreSQL |
| `python -m app.seed` against a production-mode database | Not run in production mode | Low to medium. Check the printed counts |
| Caddy certificate issuance | Needs a real domain | Low |

## 6. Bundle and fresh extract (Phase 5/9)

- `scripts/make_bundle.sh` writes `bundles/paperdesk-<stamp>.tar.gz`. It excludes `node_modules`, `.venv`, `.next*`,
  `__pycache__`, every `*.db`, `*.dump` and `*.pdf`, all `.env*` except `.env.example`, `backups/`, `backend/backups/`,
  `backend/exports/`, `data/raw/`, `data/ocr/`, `data/processed/`, and the sandbox state folders. It refuses to build if a
  forbidden file slips through.
- **Decision:** the bank exports are excluded from the bundle. They hold the full bank, including licensed content. The
  owner carries them separately, and `bootstrap.sh --bank` takes one.
- **Board PDFs** are excluded. The sample PDFs under `docs/evidence/` are excluded too. The app does not need any PDF at
  runtime.
- **Kept, with licence attribution (R-93):** `backend/migrations/data/0017_mt5_drafts.json` and `0019_mt6_auto_drafts.json`.
  The migrations need them to rebuild the bank.
- **Final bundle:** `bundles/paperdesk-20261011-115345.tar.gz` (631 files, 44 MB). The forbidden-file check found zero
  matches (no `.db`, `.pdf`, `data/raw`, `backups`, `exports`, or `.env` other than the two `.env.example` templates).
  The first build was refused by that check because its pattern also matched `frontend/.env.example`. The pattern was
  corrected, and the check did what it is for.
- Fresh extract of the final bundle at `/tmp/test-bundle` (removed afterwards): `bootstrap.sh` created `backend/dev.db` (the extract's own file, not the owner's),
  applied the migrations, restored the bank (149 inserted, 9,504 already present), and reported the expected counts.
  `run_dev.sh --backend-only` served `/api/health` with schema head 0021. The test used the owner's venv through
  `PAPERDESK_VENV` and skipped `npm ci`, because `/tmp` is a 1 GB tmpfs.

## 7. Incidents and corrections during this turn

- **Blank environment values set the wrong defaults (fixed).** `os.getenv(name, default)` returns an empty string when the
  variable is set but blank. A `.env` copied from the template therefore gave an empty super-admin password in
  development. `config.py` now uses an `_env()` helper that treats blank as unset. The database URL and migration URL
  use the same `or` fallback. Production still refuses blank secrets through the existing guards.
- **Restore script used the wrong interpreter (fixed)** when run outside the repo's venv, and bootstrap hid the failure
  behind a JSON parse error. Both fixed.
- **`--replace` would archive most of the bank from a truncated file (guard added).** The guard is described in 3.3.
- **Disk and memory pressure.** `/tmp` (a 1 GB tmpfs) filled up twice: once from pytest migration databases, and
  again from restore exports. I removed only my own scratch files. The owner's backups were not touched.
- **Accidental copy of `dev.db` into `/tmp`.** I copied the owner's dev.db to `/tmp` by mistake and deleted the copy right
  away. It was never written, and its hash was rechecked.
- **Browser suite run killed for memory**, then rerun (section 4.4).
- **A fixture dropped a shared schema** during the first PostgreSQL run. Fixed (R-86).

## 8. Files changed or added (this turn, main items)

- Backend: `app/config.py` (`_env`, `LOG_LEVEL`), `app/main.py` (stdout logging), `app/db_url.py`, `app/startup_guard.py`,
  `app/database.py`, `migrations/env.py`, `migrations/versions/0020_*`, `0021_*`, `app/routers/platform_review.py`,
  `scripts/restore_bank.py`, `scripts/bank_counts.py`, `Dockerfile` (restore tooling copied in).
- Tests: `tests/test_restore_bank.py`, `tests/test_production_config.py`, `tests/test_production_0020_urdummlu.py`,
  `tests/test_production_class_policy.py`, `tests/test_auth_hardening.py` (stamps head).
- Frontend: `lib/api.ts` (base URL), `lib/types.ts`, `app/super/review/page.tsx`, `.env.example`, `vercel.json`.
- Root: `.env.example`, `.gitignore`, `README.md`, `DEPLOY.md`, `RISK_REGISTER.md`, `docker-compose.prod.yml`,
  `scripts/bootstrap.sh`, `run_dev.sh`, `make_bundle.sh`, `restore_bank.sh`, `migrate_sqlite_to_neon.sh`.
- Evidence: `docs/evidence/` (the logs listed in section 4), `docs/evidence/phase2_3/` (browser checks).

## 9. Leftovers and cleanup

- Pre-existing build folders not removed: `frontend/.next-g2`, `frontend/.next-walk8`, `frontend/.next_build.log`. The
  browser suite creates `frontend/.next-ui-test`. All are ignored by `.gitignore` and by the bundle.
- Backups kept: `backend/backups/dev_before_production_20261011-094050.db` (the Phase 0 copy of dev.db), `backups/sqlite-pre-migrate-20261011-101125.db` (the migration demo's verified source copy), the two Postgres dumps from earlier turns, and the Phase 0 export set. The scratch `pre-restore-*` files created by my verification runs were removed. Keep one off-server copy of each.
- No live servers were left running. The API and web processes from the earlier turn were not running when this turn
  started.

## 10. What the owner should do next

1. Confirm the us-benchmark scope (3.2.1) and the quarantined rows (3.2.4).
2. On a machine with Docker, run `docker compose -f docker-compose.prod.yml --env-file deploy/.env.production config`,
   then `scripts/deploy.sh`. Then run the Postgres suite once against PostgreSQL 16.
3. Decide whether to deploy Option A (compose) or Option B (Neon and Vercel). For B, run `migrate_sqlite_to_neon.sh` and
   then redeploy the web app with `NEXT_PUBLIC_API_URL` set.
4. Read `RISK_REGISTER.md` R-84 to R-93 before go-live.
