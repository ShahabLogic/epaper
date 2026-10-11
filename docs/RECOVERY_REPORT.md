# Recovery report — diagnosis only (2026-10-10)

Scope: Phase R (diagnose, do not fix) and Phase R.2 (report and stop). Nothing was fixed, rebuilt, reset, approved, committed or fetched. No scraper was run. `dev.db` was not written.

## 0. What happened, as far as the workspace shows

The workspace files were restored from a snapshot at **16:01 on 2026-10-10**. Every file carries that timestamp, so mtimes cannot show what changed after the restore. Most of the files survived. Installed tooling did not, and the PDF folders were emptied.

Survived: source code, migrations, `dev.db`, the scratch database, OCR outputs, the manifest and index, the Phase C–G code, the test logs, and the MEGA-TURN #5 documents.

Lost: the Python virtualenv, the frontend `node_modules`, the PostgreSQL install, the Playwright browser cache, the `data/raw/past_papers/` PDFs (147 files, 406.8 MB before the loss), and `data/raw/model_papers/` (3 BIEK copies).

## 1. Environment state

| Item | Check | Result |
|---|---|---|
| `backend/.venv` | `.venv/bin/python -c "import fastapi, sqlalchemy, alembic, weasyprint, openpyxl"` | **Missing.** There is no `.venv/bin/python`. System `python3` has no `fastapi`. The venv is not functional. |
| Backend requirements | `backend/requirements.txt` | Present (16 lines). This is the rebuild input. |
| `frontend/node_modules` | `ls frontend/node_modules/.bin` | **Missing.** `frontend/package.json` and `package-lock.json` are present. Node v20.20.2 and npm are installed. |
| Playwright | `from playwright.sync_api import sync_playwright` | Cannot run (no venv). The browser cache `~/.cache/ms-playwright` is **absent**. Chromium's system library `libnspr4` is **absent**. |
| Docker | `docker ps` | **Not installed** (`docker: command not found`). It was never accessible to this user. |
| Postgres | `pg_isready -h 127.0.0.1 -p 5432` | **Not installed** (`pg_isready` not found; `/usr/lib/postgresql` absent; the `postgresql` package is not installed). A TCP connect to 127.0.0.1:5432 is **refused**. The apt install from last turn did not survive. |
| Tesseract | `which tesseract` | **Not installed.** The OCR outputs survive, so OCR does not need to re-run. |
| App servers | `curl` on 8000 and 8001 | Both return **000 (no server)**. Our stack used 8001, not 8000. |

Processes. None of them are ours. Three root-owned processes are running and were not started by us: a Jupyter server (pid 510), a uvicorn on port 49999 (pid 546, `/root/.server/.venv`), and a node eval (pid 586). An IPython kernel (pid 547) is also running. I did not touch them. There are no orphaned test, Next, Playwright or Chromium processes.

## 2. Database state

`backend/dev.db`
- **SHA-256:** `ca2c4e73f41cfaed88e83687388ea5eb281ab899562084c4728e6a7e8fee823b`. This matches the post-migration baseline recorded last turn.
- **Alembic head:** `0016_ustad_retag_source_note` (read from `alembic_version`; the `alembic` CLI cannot run without the venv).
- **Row counts:** questions 149, papers 0, schools 2, users 6, source_purges 0, audit_log 0, question_slos 0, pdf_files 0, pdf_pages 0, saved_searches 0.
- **Question breakdown:** Authored 87 approved; MBZUAI/UrduMMLU 50 approved; Ustad 360 12 quarantined.
- **Backup:** a pre-migration backup was taken before the 0016 migration per the approval. Its file name and hash were not re-checked in this turn.

Migrations 0013, 0014 and 0015 are applied. The chain 0001–0016 exists in `backend/migrations/versions/`, and `dev.db` is at the head.

Non-UI test suite: **not run in this recovery turn**, because the venv is missing. The last recorded results are from the logs, not from a rerun:
- SQLite: `docs/evidence/mt5_r53_sqlite_suite.log` (EXIT=0).
- Postgres: `docs/evidence/mt5_r53_pg_suite.log` (EXIT=0).
- UI: `mt5_r53_ui_sqlite.log` and `mt5_r53_ui_pg.log` (50 passed each).

Scratch database `backend/expansion/phase_b_validation.db`: head 0016; questions 1,580; pdf_files 147; pdf_pages 1,021. Current sha `87c453a4…`. No earlier hash was recorded, so I cannot confirm it is unchanged.

## 3. MEGA-TURN #5 work state

| Item | Landed? | Evidence |
|---|---|---|
| **R-59** Ustad 360 re-tag | **Yes.** Zero rows have an Ustad upstream with `source_dataset='MBZUAI/UrduMMLU'`. The 12 rows are `Ustad 360`, quarantined, with the owner's note. | dev.db query |
| **R-53** `/super/review` | **Code yes, live route not verified.** `backend/app/routers/platform_review.py` (prefix `/api/super/review`, including `/export-audit`) and `frontend/app/super/review/page.tsx` both exist. `curl` returns 000 because no API is running. No live check was possible. | source files |
| **R-66** mark filter | **Not changed (as intended).** `frontend/app/question-bank/page.tsx:26` still has `const MARK_CHOICES = [1, 2, 3, 5, 8, 10];`. The owner has not decided. | grep |
| Migrations 0013–0015 | **Yes**, applied to `dev.db` (head 0016 chain). | alembic_version and migration files |
| OCR stack | **Tesseract not installed.** | `which tesseract` |
| OCR run | **Complete, not re-run.** `data/ocr/pages/` has 144 files; `data/ocr/ocr_run.log` ends with "ALL DONE". | files |
| BISE Attock retry | **Not done, as the owner required.** Dropped after one retry (`DATA_SOURCES.md` §12.4). No retry in any log. | DATA_SOURCES §12.4 |
| Phase C PDF library | **Built.** `backend/app/routers/library.py`, `frontend/app/library`, `backend/tests/test_pdf_library.py`. Index in the scratch DB (147 `pdf_files` rows, 1,021 `pdf_pages` rows). **The PDFs needed to open a result are gone**, so `/library` document downloads will fail until they are re-fetched. | files; §4 |
| Phase D mark search | **Code present.** `backend/tests/test_bank_search_phase_d.py`; `frontend/app/question-bank/page.tsx`. The screenshots in `docs/evidence/mark_search/` are **not verified** (the screenshot step is still open, R-61 Open). `counts.json` is listed as present but not checked. | files |
| Phase E OMR | **Built.** `backend/app/routers/omr.py`, `backend/tests/test_omr_phase_e.py`. `docs/evidence/omr/` exists; its contents were not checked in this turn. | files |
| Phase F bulk review | **Built.** `backend/app/routers/review_bulk.py`, `frontend/app/admin/review`, `backend/tests/test_review_phase_f.py`, `backend/tests/test_platform_review.py`. | files |
| Phase G report | **Written.** `docs/MEGA_TURN_5_REPORT.md`, `COMPLETION.md` §11, `DATA_SOURCES.md` §16, and `RISK_REGISTER.md` (R-59 to R-65 entries present). All four confirmed present by grep. The `COMPLETION.md` §11 update is recorded as not done in the session memory, so re-check it before relying on it. | grep |

Open owner decisions, unchanged from last turn: approval of platform-queue drafts. **Correction:** the 1,410 UrduMMLU drafts are in the scratch validation DB (`backend/expansion/phase_b_validation.db`, 1,410 `draft`), **not** in `dev.db`, which has 0 pending rows. The `RISK_REGISTER.md` wording describes the scratch DB, not the owner's database; the mark scheme (R-66); the two multi-subject BIEK booklets (`c0930349`, `908560bd`); the AI provider key.

## 4. Scraper state

**CAPTCHA.** **No CAPTCHA is recorded anywhere in the workspace.** I could not identify a domain that triggered one, and I am not going to infer one.
- The only documented stop is the **20% Drive-failure rule**. `scripts/fetch_past_papers.py:272` prints `STOP: Drive failures above 20%`, and `DATA_SOURCES.md` §12.4 and §14 record 36 of 177 Drive links returning HTTP 404 (20.3%). The links were Google Drive links. The 404s are recorded as HTTP errors, not as challenge pages.
- The grep hit for "captcha" in the workspace is a single line of OCR text from a PDF page (`data/ocr/pages/6252b49d.json`). It is the word "Captcha" inside a cryptography question. It is not an anti-bot page.
- The saved BISE Multan HTML pages contain no captcha or challenge text (0 hits).
- The fetcher has no CAPTCHA handling. `grep` for "CAPTCHA", "challenge" and "blocked" in `scripts/` finds nothing relevant.

**PDFs in `data/raw/past_papers/`.** **0 files, 0 bytes.** The folder was 147 files and 406.8 MB before the restore. `data/raw/model_papers/` does not exist.
- Other PDFs still present: `data/raw/biseatd/` (3 SLO documents).

**Manifests.**
- `data/raw/past_papers_manifest.jsonl`: 183 lines. SHA-256 `4eea11ed45aaf408f3dc9a1353d43517ddc2e9ba35a9c0f4d654376a6ad2d210`. Intact.
- `data/raw/past_papers_index.json`: SHA-256 `79067dbe5cb5ccf5e16ff8213f431273035965bbad1982acb5afe69830a7f396`.
- I did not record hashes before the loss, so these are baselines from now, not a comparison.

**Logs.** `data/raw/refetch.log` (147 verified, 0 failed) and `data/raw/refetch_mt5.log` (the re-fetch I ran last turn, 147 verified, 0 failed). The files they describe are no longer on disk.

## 5. Workspace integrity

- **Not a git repository.** There is no `git status` to consult.
- **Timestamps are not informative.** 511 files under `backend/`, `frontend/` and `docs/` are "newer than 24 hours", all from the 16:01 restore.
- **Leftover build outputs** from earlier turns (sizes as measured last turn): `frontend/.next-g2` (21 MB), `frontend/.next-walk8` (38 MB), `frontend/.next-ui-test` (24 MB), and `frontend/.next_build.log`. The production `frontend/.next` is absent.
- **Half-built files:** none found. `docs/RECOVERY_REPORT.md` is this file.

## 6. Recommendation

**Rebuild the environment first, then resume. Do not run the scraper.**

1. **Rebuild `backend/.venv`** from `backend/requirements.txt`. Then confirm the packages it lists import. Check any system-library-dependent package separately.
2. **Rebuild `frontend/node_modules`** with `npm ci` from `frontend/package-lock.json`. Use `./node_modules/.bin/tsc --noEmit`, not `npx`.
3. **Re-install PostgreSQL** with apt, if the Postgres suite is wanted. The psycopg runner under `~/.config/paperdesk/` was not re-checked in this turn.
4. **Re-install Playwright Chromium and its system libraries** (`playwright install chromium`, then `install-deps chromium`) if the UI suite is wanted.
5. **Run the non-UI suite on SQLite** to confirm the restored code. Compare against the logged count. Check `dev.db` is still `ca2c4e73…` afterwards.
6. **Verify R-53 live** by starting the API on 8001 against a scratch database (not `dev.db`), then checking the `/api/super/review` routes as SuperAdmin.
7. **Re-fetch the 147 library PDFs only with your approval.** `scripts/fetch_past_papers.py --from-manifest` uses the cleared URLs and takes about 5 minutes at 2 seconds per domain. The BIEK model-paper copies in `data/raw/model_papers/` are also gone and need re-fetching from `biek.edu.pk` with the same check. Until then, `/library` results cannot open their PDFs.
8. **Remove the leftover `.next-*` build folders** if you want the snapshot smaller. They are regenerable.

The phase to resume from is **Phase G verification** (steps 1–6 above), then the owner's decisions (R-66, the BIEK booklets, platform approval). Phases C–F are built and need only the environment rebuild to verify again.

I have not acted on any of these steps. Waiting for your instruction on which to run.

## 7. Phase 1 rebuild results (after owner approval, 2026-10-10)

Phase 1 only. Phases 2–5 were not started. No scraper, OCR run, approval, commit or reset was performed.

| Step | Result | Evidence |
|---|---|---|
| 1.1 venv from `requirements.txt` | Built with Python 3.13.16. `import fastapi, sqlalchemy, alembic, weasyprint, openpyxl` OK (WeasyPrint 70.0). No system libraries needed to be installed. | `docs/evidence/recovery_pip_install.log` |
| 1.2 `npm ci` + `tsc --noEmit` | `npm ci` exit 0. `./node_modules/.bin/tsc --noEmit` exit 0. | `docs/evidence/recovery_npm_ci.log`, `recovery_tsc.log` |
| 1.3 tesseract + langs + ocrmypdf | Tesseract 5.5.0; `eng` and `urd` present; ocrmypdf 16.7.0. | `docs/evidence/recovery_apt_tesseract.log` |
| 1.4 non-UI SQLite suite | **291 passed, 1 skipped**, EXIT 0. Matches the logged count. `pytest` 9.1.1 was installed into the venv because it is not in `requirements.txt` (deviation). | `docs/evidence/recovery_sqlite_suite.log` |
| 1.4 dev.db hash after suite | `ca2c4e73f41cfaed…e823`, unchanged. | `sha256sum` |
| 1.5 API on 8001 | Running (pid 4708), against a **scratch copy** `/tmp/recovery_scratch.db` (copied from dev.db, hash `ca2c4e73…`). `dev.db` was not the database. | start_process |

### 1.5 route checks (scratch API, port 8001)

| Request | HTTP | Meaning |
|---|---|---|
| `GET /api/super/review` (bare, as in the instruction) | **404** | No handler on the bare prefix. |
| `GET /api/super/review/summary` as SuperAdmin | **200** `{"pending":0,…}` | R-53 live. |
| `GET /api/super/review/queue?page=1` as SuperAdmin | **200** `total 0` | R-53 live. |
| `GET /api/super/review/export-audit` as SuperAdmin, no `month` | **422** (`month` required) | Route exists; needs `?month=`. |
| `GET /api/questions/mark-values` | **405** | **Not an endpoint.** The 405 comes from `/api/questions/{question_id}` (PATCH/DELETE). No dynamic mark endpoint exists. |
| `GET /api/library/search?q=physics` as teacher | **200** `total 0` | Library empty on `dev.db` (0 `pdf_files`). |
| `GET /api/library/search` as SuperAdmin | **403** | By design: platform admin has no school. |
| `GET /api/tools/omr-sheet` | 405 (POST route) | Exists. |

R-66: `frontend/app/question-bank/page.tsx:26` still has the hardcoded `MARK_CHOICES = [1, 2, 3, 5, 8, 10]`, and no mark-values endpoint exists. The owner's decision is still open.

### Database facts confirmed in Phase 1

- `dev.db` status counts: `approved 137`, `quarantined 12`, `pending 0`. Head `0016_ustad_retag_source_note`. R-59 check: 0 UrduMMLU-tagged Ustad rows; 12 Ustad 360 rows, all `quarantined`.
- **The 1,410 UrduMMLU drafts are not in `dev.db`.** They exist only in the scratch validation DB: `draft / MBZUAI/UrduMMLU 1410`, `draft / AI-generated (offline) 21`, `approved / UrduMMLU 50`, `approved / Authored 87`, `quarantined / Ustad 360 12`.

### Open items for the owner (not done)

- Confirm the owner's database is `dev.db` (149 rows, no drafts), and whether the 1,410 drafts should be migrated into it. This is the deferred "1,410 UrduMMLU drafts migration".
- The API on 8001 (pid 4708) is still running on the scratch copy. Stop it with `stop_process api-server-scratch-copy-7a6d4982` when done.
- `/tmp/recovery_scratch.db` is a copy outside the workspace; it is not persisted.
- The UI suite (`scripts/run_ui_tests.sh`) was not run; Playwright Chromium is still not installed.
- PostgreSQL is still not installed.

Phase 2 (BISE Lahore) is waiting for your go-ahead. Phase 1 is complete.
