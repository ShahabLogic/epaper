# Production hardening report — MEGA-TURN #4

**Date:** 2026-10-10 (Asia/Karachi) · **Scope:** Phase 0, A, B, C, D, E, F, and the source-terms check.
**Not done, by instruction:** the data-expansion brief, SLO tag commits, and Package B. Nothing was deployed to a real host and no email left the sandbox.

## 1. Headline

| Area | Status |
|---|---|
| Postgres 16 regression (non-UI + UI) | **Pass.** Both on verified-empty databases. |
| SQLite regression (non-UI + UI) | **Pass.** Same totals. |
| Target (285+ on each database) | **295 on each** (245 non-UI + 50 UI) |
| D-17 live check | **Pass, 10/10** against a live API on a Postgres test database |
| G-2 screenshots | **Pass.** Dev: demo panel present. Prod-mode API: panel absent. |
| `dev.db` reset | **Done.** 0 audit rows. Stray row kept in backups. R-52 logged. |
| Source terms check | **Done.** Owner-cleared, manual-only, and automated-fetch lists in `DATA_SOURCES.md` §12 |
| Bug found and fixed | `openpyxl` missing from `backend/requirements.txt` (XLSX import would fail in a fresh image) |

**Open items are listed in §6.** Two need an owner decision.

## 2. Sandbox reset and recovery

The sandbox was reset between sessions. The Docker daemon, its binaries, the `pd_pg16` container, the Python venv, the frontend `node_modules`, and the Chromium libraries were all lost. `/tmp` was also wiped.

Rebuilt: Docker 26.1.5 (`docker.io`), `postgres:16` (**16.15**), `mailhog/mailhog`, a backend venv, `npm ci` for the frontend, Playwright Chromium and the unpacked system libraries.

The Postgres password is stored at `~/.config/paperdesk/pg16_pw.txt` (mode 600, outside the repo). Logs were redacted: the password appeared in two UI logs and has been replaced with `REDACTED_PG_PASSWORD`.

**Discrepancy to disclose.** Phase A recorded Postgres **17.11** (the earlier container). The rebuilt container is **16.15**. The production compose file pins `postgres:16`, so 16.15 is the version that matters. Phase A's migration result still stands on a 16.x server; I did not re-run `alembic upgrade head` on this container.

## 3. Phase 0 — loose ends

| Item | Result | Evidence |
|---|---|---|
| 0.1 README warning | Done (earlier) | `README.md` |
| 0.2 Production guard | Done (earlier). Exit codes 3, 3, 1, 0 for four configurations. | `docs/evidence/prod-guard/` |
| 0.3 Stray audit row | **Reset.** Row: id 1, `principal@school.pk`, `user.login`, 2026-10-09 18:12:13 UTC. Origin unknown. The reset script's checks all pass: 149 questions, 137 proposals (101 pending, 36 ambiguous, 0 committed), 0 papers, 2 schools, 6 users, Tier B off. Audit rows: **0**. Backup: `backend/backups/dev_before_reset_20261010-115726.db`. | `backend/backups/reset_log.txt`, R-52 |
| 0.4 D-17 live check | **10/10.** Refused with 409 naming `PHY9-3.1`. Nothing changed on refusal. Confirmed change with `drop_stale_slos=true` returned 200, dropped the tag, and wrote `question.slo_tags_dropped`. Ran against a live uvicorn on `paperdesk_test` (Postgres). | `docs/evidence/d17/d17_live_check.py`, `.log` |
| 0.5 G-2 screenshots | **Pass.** Dev API (`APP_ENV=development`): panel present, 1 instance, password not prefilled. Prod-mode API (`APP_ENV=production`, `/api/config` returns `demo_accounts: []`): panel absent. | `docs/evidence/g2/login-dev-1366.png`, `login-prod-1366.png`, `g2_login_check.py` |

**Limit of G-2.** Both checks used `next dev` on the frontend, not a production build. The panel is driven by `/api/config`, so the API-side control is what was tested. A production build (`next build && next start`) was not run in this session. The earlier build-based check (`docs/evidence/phase0/login-prod-1366.png`) predates this one.

**dev.db safety.** The dev API for G-2 ran on a copy of `dev.db` at `/tmp/g2_dev_copy.db`. The D-17 check ran on Postgres. No sign-in touched `dev.db`. After all checks, `dev.db` has 0 audit rows.

## 4. Phases A–E

### Phase A — Postgres migration
- Alembic `upgrade head` clean on Postgres through revision 0012 (`docs/evidence/pg16_alembic_upgrade.log`). The 8 append-only triggers (`audit_log`, `duplicate_decisions`, `paper_revisions`, `source_purges`: no UPDATE and no DELETE) were checked live this session on the fresh `paperdesk_suite_pg` database.
- **For owner acknowledgement:** migration `0002_slice2_multitenancy.py` has a data-literal change (`backend/migrations/versions/0002_slice2_multitenancy.py`). It was made to make the migration run on Postgres. Please confirm it is acceptable.

### Phase B — deployment stack
- Compose, Caddy, Postgres and backup services, and the non-root multi-stage images, all verified earlier (`docs/DEPLOYMENT.md` §10). Health 200, root redirect 307 to `/login`, PDF generated in the container (222,056 bytes), and a backup restored into a scratch database with matching row counts.
- **Visual check of the sample PDF: done this session.** Page 1 is correct (`docs/evidence/prod-stack/verify_report.sample.p1.png`).
- **Rebuilt this session:** the backend image, to pick up the `openpyxl` fix. It imports `openpyxl`, `weasyprint` and `pymupdf`, and it runs as uid 10001.
- **Not re-run this session:** the full stack (`scripts/deploy.sh`, `verify_prod_stack.py`). Repeat before a real deployment.
- **Open decision:** `/api/health` does not check the database. Add a ping only with the owner's OK.

### Phase C — email (MailHog only)
- `backend/tests/test_mail_smtp.py`: **5/5** with MailHog running, including the live test `test_invite_email_arrives_in_mailhog` (it skips when MailHog is absent). Covered: `test_smtp_adapter_swaps_via_env`, `test_invite_email_contains_valid_url`, `test_invite_email_link_matches_stored_token_hash`, and `test_smtp_without_a_host_fails_loudly`.
- MailHog is bound to `127.0.0.1` only. Containment is enforced in code: non-loopback SMTP hosts are refused.
- Summary: `docs/evidence/mailhog/mailhog_inbox_summary.txt`.

### Phase D — analytics
- `backend/tests/test_analytics.py`: **10/10**. Covers top used, never used, duplicated, coverage heat-map, papers by teacher, tenant isolation, and empty-bank shapes.
- Tenant-isolation test rewritten to use two fresh schools. The earlier version wrote into the seeded Demo school (see §7).
- `backend/tests/test_ui_analytics.py`: **3/3**. Principal numbers match the API. Teacher is redirected with no analytics numbers rendered.
- Screenshots: `docs/evidence/ui-walk/analytics-*.png`. Log: `docs/evidence/ui_analytics_walk.log`.

### Phase E — regression sweep

| Run | Non-UI | UI | Total | Evidence |
|---|---|---|---|---|
| Postgres 16.15 (verified-empty DB) | 245 passed, EXIT 0 | 50 passed, EXIT 0 | **295** | `pg16_nonui_fresh_run2.log`, `pg16_ui_fresh_run2.log` |
| SQLite (fresh temp DB) | 245 passed, EXIT 0 | 50 passed, EXIT 0 | **295** | `sqlite_nonui_fresh_run1.log`, `sqlite_ui_fresh_run1.log` |

- Every Postgres run first checked that the database had 0 tables. The runner exits if the reset fails.
- The UI runs booted the API on :8001 and `next dev` on :3001. The sign-in fix is covered by `test_ui_auth_session` (inside the 50).
- `dev.db` SHA-256 `def0b44f…` (before the reset) was unchanged across every test run.
- Invalid runs kept as evidence: `pg16_nonui_run_final2.log` (dirty DB) and `pg16_slice1only.log` (stale state). See `pg16_nonui_run_final2.INVALID.txt`.

## 5. Phase F — documentation and register
- `RISK_REGISTER.md`: **R-19 closed** (Postgres verified). **R-52 added** (unexplained audit row; open, monitor).
- `docs/DEPLOYMENT.md` §10.1: re-verification record and the image rebuild.
- `README.md`: the R-19 pointer now reads as verified.
- `COMPLETION.md`: addendum (§10) added.
- Source terms: `DATA_SOURCES.md` §12. Summary is in §8 below.

## 6. Open items

1. **Owner decision:** acknowledge the migration `0002` data-literal change (Phase A).
2. **Owner decision:** whether `/api/health` should check the database (Phase B).
3. **Re-run before deployment:** the full Compose stack and `verify_prod_stack.py`, because the backend image changed.
4. **Monitor R-52:** if an unexplained `user.login` appears on `dev.db`, that is a bug.
5. **Containers:** `pd_pg16` and `pd_mailhog` are stopped, not removed, so the state can be re-verified. Remove them with `docker rm -f` when no longer needed.
6. **Sandbox networking:** `ss` shows `socat` processes listening on `169.254.0.21` for every listening port, including Postgres (5432) and MailHog (1025/8025), even though Docker binds those to loopback. The `socat` processes look like the sandbox's own port forwarder, but I have not confirmed that. Postgres uses a 32-character random password, but the exposure should be reviewed by whoever owns the sandbox.

## 7. Errors and fixes in this session

- **`openpyxl` missing from `requirements.txt`.** The app imports it at runtime for XLSX import, and its comment assumed it "ships with the app". A fresh image would have failed on XLSX upload. **Fixed:** `openpyxl>=3.1` added. Confirmed in the rebuilt image.
- **Phase E Postgres runner (from the previous session):** its reset silently failed, so the runs used dirty data. The new runner checks for zero tables and stops on failure.
- **Phase D tenant-isolation test (from the previous session):** wrote into the seeded Demo school, which broke `test_slice1`'s count. Fixed to use two fresh schools.
- **My own manual check on 2026-10-10:** I ran `test_slice1` against `paperdesk_suite_pg` before the run that counts. The runner resets that database on every run, so no reported result is affected.
- **UI runner glob (my error, fixed):** the glob expanded in the wrong directory and pytest saw a literal path. Corrected, and the rerun passed.

## 8. Source terms check (no content fetched)

Full table: `DATA_SOURCES.md` §12. Robots.txt and terms were read; no page content was fetched.

- **Owner-cleared (fetch allowed, public board papers):** BIEK, BISE Lahore, BISE Multan, FBISE, BISE Attock, Wayback snapshots. Two robots files could not be retrieved (BISE Multan, BISE Attock). Re-fetch them before any fetch.
- **Automated fetch allowed, scope-limited:** AlQalam (rule 4: robots and terms both allow it). Public exam papers only. Its coaching notes are excluded by the brief. **Owner to confirm.**
- **Manual reference only:** Taleem360 (ToS bans scraping and data mining), PakBoards (ToS bans bulk bot access), Ilmkidunya (no ToS found; site is all rights reserved), Zahid Notes (no ToS found; notes), Rashid Notes (robots unreachable; no ToS), Hira Academy (ToS bans reproduction of its original content). **Hira is a judgment call; owner to confirm.**
- **Blocked:** PCTB (all rights reserved), commercial banks.
- **Note:** `biselahore.com` has an EU Art. 4 TDM reservation header with no signal values set. No restriction is expressed, but the owner should know.

## 9. Status

Stopped at Phase F as instructed. The data-expansion brief has not started. No SLO tags were committed. Package B is held for owner review. Awaiting sign-off.
