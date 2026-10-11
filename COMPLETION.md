# COMPLETION — PaperDesk recovery turn

**Date:** 2026-10-09 (Asia/Karachi)
**CODING STATUS: COMPLETE**

The Step 2.5 full suite is clean: **265 passed, 0 failed, 0 skipped, 0 timed out** (230 s, `HARNESS_EXIT=0`). The target was 265. `dev.db` was unchanged by the suite (sha256 `d1987f88…f866` before and after).

Coding is complete. Owner sign-off items are listed below and are not coding work.

---

## Addendum — MEGA-TURN #2 close (2026-10-09, later)

Supersedes the test count and dev-DB state above where they differ.

- **Auth mode (owner decision):** keep the dev-only demo panel, which lists the seed accounts with their passwords and fills the form on click. It shows only when `APP_ENV=development`. Production hides it and refuses to start on any known development password. All accounts are bcrypt-hashed. Every protected route requires a JWT.
- **Create-user option (new):** `python -m app.create_user` creates a real account. It refuses duplicate emails, passwords under 10 characters, and unknown schools, and in production it refuses known development passwords. It writes a `user.created` audit row without the password. Five tests in `tests/test_create_user.py`.
- **Full suite:** **270 passed, 0 failed, 0 timed out**, `HARNESS_EXIT=0`, with `--timeout=90`. The count rose from 265 by the five create-user tests.
- **Browser walks (test stack, temp DB, never `dev.db`):** A version restore and diff PASS. B D-02: the archive button is disabled on shared board questions, and the server returns 409 (PASS). C takedown dry run, purge and "content removed" PASS (12 paper slots marked). D PDF export PASS, with a download and valid `%PDF-` bytes. The inline view was not checked visually, because headless Chromium has no PDF viewer. E analytics and question-bank counts PASS. Evidence: `docs/evidence/phase5/`, `findings.json`.
- **dev.db:** reset to the clean seed state on this run (149 questions, 137 proposals with 101 pending and 36 ambiguous, 0 committed, 0 papers, 2 schools, 6 users, 0 purges, Tier B off, 0 audit rows). Dev servers are running on 8000 and 3000.
- **R-51 added** (test data leaked into the working database). R-49 was already used for the test-harness row, so the owner's "R-49" request was filed as R-51.
- **Not verified:** a visual PDF render in a headed browser. The analytics page on the dev stack, because loading it would write `user.login` rows to `dev.db`.

---

## 1. What ships

One line per feature.

- **Seed bank:** 50 Tier A MCQs with provenance, 87 authored questions, 3 patterns, 36 SLOs, and two demo schools. Tier B is off.
- **Auth and tenancy:** JWT on every request except sign-in and public config. bcrypt-hashed passwords. No auto-login. School-scoped data. Invitations with expiry, revoke and regenerate.
- **Production guard:** refuses to start without a strong `JWT_SECRET`, without non-default seed passwords, or when an account still uses a known dev password.
- **Environment separation and reset:** `scripts/reset_dev_db.sh` backs up `dev.db`, rebuilds it from seed, verifies the counts, and logs the reset. It refuses in production or when port 8000 is busy.
- **Question bank:** server-side pagination (25 per page). Filters, the Bloom meter and SLO coverage are computed over the whole filtered set. Edit, archive and restore.
- **Flags and review queue (D-01):** any teacher can flag a question. The SchoolAdmin resolves flags.
- **Near-duplicates (D-02):** surfaced for a human decision, not guessed at.
- **Takedown:** source registry at `/super/sources`. Dry run by default. Purge only with the dry run's manifest hash. Reinstate needs a reason. Purge history at `/super/purges`. Withdrawn questions show the owner's notice, not their content (D-12).
- **Papers:** generation from patterns and chapter quotas. PDF, DOCX and QTI 2.1 export. Variants. Revision history with diff and restore.
- **Cognitive quotas:** applied only where a published K/U/A split exists. Otherwise the report says so.
- **SLO tagging:** heuristic proposals in a decision queue. Every tag carries provenance (`board`, `authored`, `inferred`). Inferred tags show an amber badge. Nothing is auto-classified or committed.
- **School certification (Slice 8, D-16):** a SchoolAdmin can certify an inferred tag for their own school only. Certified tags read green to that school's teachers. Other schools still see amber. Certified tags count as non-inferred in the disclosure.
- **Stale SLO tags (D-17):** a subject change that would orphan SLO tags is refused with 409 and lists the stale codes. Dropping them requires an explicit `drop_stale_slos=true`, which is audited.
- **Imports:** template, field list, preview and commit.
- **AI generation:** generation and upload with a judge step. Output goes to a draft queue, and nothing reaches the bank without approval. The build ships the offline provider.
- **Analytics:** admin and school endpoints. See gap G-1 below.
- **Urdu rendering:** Urdu text on the review screen, including SLO basis lines, uses the Nastaliq font (fixed in Step 2.5).
- **Browser suite:** Playwright tests in `backend/tests/test_ui_*.py`, run through `scripts/run_ui_tests.sh`, which seeds a temp DB and runs the proposal step first.

## 2. Tests

- **Total:** 265 passed, 0 failed, 0 skipped, 0 timed out. This covers the backend pytest suite and the browser suite in one run. Six warnings, all library deprecation notices.
- **Browser modules run alone:** `test_ui_urdu_fonts.py` 12 passed. `test_ui_package_b.py` 8 passed.

## 3. Database state (after the Step 5 reset)

| Check | Result |
|---|---|
| Questions | 149 |
| Proposals | 137 (101 pending, 36 ambiguous) |
| Committed SLO tags | 0 |
| Papers | 0 |
| Schools | 2 |
| Users | 6 |
| Purges | 0 |
| Tier B enabled | 0 schools |
| Alembic head | `0012_slo_certifications` |
| audit_log | 0 rows in the new DB |

The pre-reset `dev.db` had 11 `audit_log` rows, and their origin is not explained by any test or script in this build. The backup `backend/backups/dev_before_reset_20261009-071150.db` keeps them. The reset line in `backend/backups/reset_log.txt` is the audit record.

Dev servers are running: the API on 8000 and the frontend on 3000. `/api/config` reports `development` with the demo block. The login page returns 200.

## 4. Remaining for the owner

These are not coding tasks.

1. **SLO tag review.** Walk the 50 Tier A rows (25 pending, 25 ambiguous) and the 87 authored rows (76 pending, 11 ambiguous). Nothing has been committed. The 36 ambiguous proposals are not auto-classified.
2. **DEMO walk.** Click through `docs/DEMO.md` end to end on the running dev server.
3. **Legal brief.** Counsel review of `docs/LEGAL_REVIEW_BRIEF.md`. Owner and liability-cap fields are still TODOs. Tier B stays off until this is done.
4. **Real-teacher session.** Test with real teachers on the real bank.
5. **SMTP.** `MAIL_ADAPTER=smtp` exists but has not been tested against a live server. Takedown acknowledgements are sent by hand until it is wired.
6. **Package B sign-off.** Owner review of the Package B build (B1–B4), then the commit, then the demo paper regeneration (the 90 probe questions must not feed it). Confirm the Section A K3/U7/A2 fill, or report the shortfall.

## 5. Open deferred items (from `RISK_REGISTER.md`)

| ID | Item |
|---|---|
| D-03 | Split long questions into printed (a) theory and (b) numerical parts |
| D-04 | Replace the keyword heuristic with a real SLO and chapter mapping table. Needs the official SLO list per chapter. |
| D-06 | Widen official-PDF verification beyond Physics 9 |
| D-07 | Shuffle MCQ option order per variant |
| D-08 | QTI 3.0 export and a Moodle XML variant |
| D-09 | Dense (embedding) retrieval in place of the lexical scorer |
| D-10 | Bilingual AI generation (Urdu) |
| D-11 | Bulk approval with a spot-check rule for borderline items |
| D-14 | "My School's Questions" tab on the question bank |
| D-15 | Cognitive (K/U/A) spec for `PB-BISE-C9-PHY` and `CUSTOM-C9-PHY-ALT` |

Closed in this build: D-01, D-02, D-05, D-12, D-13, D-16, D-17.

Open risks added in recovery: R-49 (test harness; mitigated), R-50 (orphaned process group; mitigated, manual port check remains).

## 6. Not built, and won't be

**Documented as deliberately not built:**

- Bulk purge across several sources in one call. One call, one source (`docs/TAKEDOWN.md` §4.6).
- Email to the takedown requester. Needs SMTP (`docs/TAKEDOWN.md` §4.6).
- A public takedown form. The published contact address is used instead (`docs/TAKEDOWN.md` §4.6).
- A second AI judge vendor. Not needed until someone wants it (`docs/PROVIDER_SETUP.md`).
- Promotion of quarantined Tier B rows to the global bank by any automated process. Promotion, if ever done, is a deliberate administrative act and is out of scope for the MVP (`docs/03-seed-content-strategy-FINAL.md`).

**Not built and not scheduled:**

- Automatic classification of the 36 ambiguous proposals and the auto-commit of SLO tags. Owner decision.
- Slice 9. Not started, per instruction.

## 7. Gaps and notes

- **G-1, analytics:** the analytics endpoints exist, and `test_auth_hardening.py` and `test_slice7_history.py` reference them. There is no dedicated analytics test file, and no separate analytics walk is recorded in this recovery. Treat analytics verification as incomplete until it is walked.
- **G-2, Phase 0 interpretation:** the owner's step 2 says there are no demo buttons, but also says the demo block appears in development. Dev (block present) and prod (block absent) were verified separately. Both are recorded in `docs/evidence/final/auth-verify/`.
- **G-3, Postgres:** the repository has only been run against SQLite. See R-19.
- **G-4, build caches:** `frontend/.next-walk8` and `frontend/.next-ui-test` (about 70 MB) are no longer referenced by `tsconfig.json`. They were not deleted. `.next-prod-check` has been removed.
- **G-5, `run.sh` permission:** `backend/run.sh` lost its executable bit in the sandbox restore. Start it with `bash run.sh`, or restore the mode.

## 8. Recovery summary

| Step | Outcome |
|---|---|
| 0. Report only | Accepted |
| 1. Diagnosis | Package B failure was environmental: the UI temp DB had no proposal step. Accepted |
| 2. Harness and full suite (run 2) | 264 passed, 1 failed (Urdu review-screen test) |
| 2.5. Urdu fix and full suite | 265 passed, 0 failed. Clean |
| 4. Docs and tsconfig | Done. See the Step 4 report |
| 5. Reset and verify | Done. All counts match. Dev servers restarted |
| 6. This report | Done |

Nothing has been committed. No SLO tags have been committed. No auth code was touched during recovery. Nothing has been deployed. Slice 8 and Slice 9 were not started in this turn. Slice 8 was already done before the recovery.

## 9. Sign-in fix (MEGA-TURN #3)

**Report:** "after entering credentials I am logged out again and see 'Not authenticated'."

**Cause (reproduced in the browser, owner-confirmed as "same tab, earlier session"):**
- The sign-in page redirected to the landing page on the mere presence of a stored token. A stale token hid the form, and the page's calls then failed.
- A 401 from a request sent with an old token cleared whatever session was stored, including a newer one.

**Fix (frontend only; `security.py` unchanged):**
- `frontend/app/login/page.tsx` confirms a stored token with `/api/auth/me` before redirecting. A stale token is cleared and the form stays up.
- `frontend/lib/api.ts`: a 401 ends the session only if it came from the token that is stored now.

**Tests:** `backend/tests/test_ui_auth_session.py` (5 tests). Both browser regression checks fail on the old code and pass with the fix.

**Full suite:** 275 passed, exit 0 (`docs/evidence/auth-diagnosis/full_run.log`).

**Evidence:** `docs/evidence/auth-diagnosis/` (DIAGNOSIS.md, repro and trace scripts, pair and full run logs).

**Open:**
- `dev.db` has one `user.login` audit row (principal@school.pk, timestamp 2026-10-09 18:12). Its source is not confirmed. The dev API log for that period is gone. The owner should decide whether to reset.
- The earlier failed full run was environmental: `node_modules` and the Python packages had been lost, and the frontend build cache was stale. A clean rerun is green.
- Not yet done from MEGA-TURN #2: README production warning, uvicorn production guard check, D-17 check, Phase 6 report.

## 10. Production hardening complete (MEGA-TURN #4, 2026-10-10) — with open items

Full report: `docs/PRODUCTION_HARDENING_REPORT.md`.

- **Regression:** Postgres 16.15 and SQLite each pass **295** tests (non-UI 245 + UI 50), on verified-empty databases. The earlier Postgres runs marked INVALID are kept as evidence and not counted.
- **Phase 0:** D-17 live check 10/10. G-2 screenshots: dev panel present, prod-mode panel absent. `dev.db` reset, 0 audit rows, stray row kept in `backend/backups/`. R-52 logged.
- **Phase A–D:** Postgres migration (0002 data-literal change pending owner acknowledgement), deployment stack (full stack re-run pending), SMTP via MailHog 5/5, analytics 10/10 and 3/3.
- **Bug fixed:** `openpyxl` was missing from `backend/requirements.txt`. The app imports it for XLSX import, so a fresh image would have failed. Confirmed in a rebuilt image.
- **Register:** R-19 closed. R-52 added (open, monitor).
- **Source terms:** `DATA_SOURCES.md` §12. Expansion sources classified; no content fetched.

**Open:** owner acknowledgement of migration 0002; the `/api/health` database-ping decision; a full Compose stack re-run before any deployment; removal of the stopped `pd_pg16` and `pd_mailhog` containers; a review of the sandbox port forwarding. The data-expansion brief has not started and is its own turn.

## 11. Question bank expansion — MEGA-TURN #5, Phases 0 to G (2026-10-10)

Stopped after Phase G for owner sign-off. Full detail: `docs/MEGA_TURN_5_REPORT.md`.

**Built**
- **UrduMMLU Tier A (A):** 1,460 draft rows: 50 approved, 1,410 pending. `source_type='dataset'`, CC-BY-4.0, chapter 0 (D-18). `/licenses` line in the owner's format.
- **Board papers (B):** 141 BISE Multan and 3 BIEK model papers fetched under the owner's clearances. BISE Attock dropped after one retry. Legal texts excluded. OCR complete: 1,021 pages (731 ok, 290 unavailable). Extraction CLI built: `--from-text` runs, `--from-image` built and not run. Unassigned papers (no class in the header) are kept as unassigned drafts, not skipped.
- **PDF library (C):** 147 documents, 144 searchable, 731 searchable pages. SQLite FTS5 (ILIKE on Postgres). `/library` in Urdu and English. Results link to the original PDF.
- **Mark search (D):** marks, item type, chapter, topic, source type, board, year and SLO filters survive pagination. `include_past` and `include_model` default on. Saved searches (personal and school). Screenshots in `docs/evidence/mark_search/`.
- **OMR (E):** A4 PDF and PNG sheets, 4 or 5 choices, three bubble styles, student block on or off, up to 100 questions on one page. `/tools/omr`.
- **Bulk review and platform queue (F, R-53):** `/admin/review`, 25 a page, bulk approve with spot-check holdback (shared implementation), bulk reject archives with a reason, every bulk action audited. `/super/review` for platform content, with the same bulk approve. SuperAdmin cannot approve school drafts. Audit rows carry `scope="platform"`. Monthly audit CSV at `/api/super/review/export-audit`.
- **Ustad 360 re-tag (R-59):** migration `0016` re-tags the 12 rows to `source_dataset='Ustad 360'`, quarantined, with the owner's note. Excluded upstreams are skipped with a log on every import.
- **`dev.db` migration:** backup taken, sha256 recorded, `alembic upgrade head` 0012 → 0016. Rows unchanged at 149. No import or reset.

**Tests:** full suite, both databases.
- SQLite: 291 non-UI passed, 1 skipped (`docs/evidence/mt5_r53_sqlite_suite.log`). UI: 50 passed on a live stack (`docs/evidence/mt5_r53_ui_sqlite.log`).
- Postgres 17.11: 291 non-UI passed, 1 skipped (`docs/evidence/mt5_r53_pg_suite.log`). UI: 50 passed (`docs/evidence/mt5_r53_ui_pg.log`).
- Total: 341 passed, 1 skipped, of 342 collected. The 320+ target is met.
- `tsc --noEmit` exit 0. `next build` exit 0, with `/super/review` in the route list.

**Deviations (full list in the report, §10):** unassigned sentinel `class_level=0` (NULL in the owner's wording); an earlier model-paper validation used an operator class of 11, against the header rule (0 drafts stored, flagged); two older tests moved to the R-59 attribution contract; Postgres is 17.11, not 16, because Docker is gone; Playwright and Chromium were installed to run the UI tests.

**Not done, by design or by owner rule:** no draft approved (1,410 are pending in the platform queue, 21 in the school queue); no SLO tags committed; no Slice 9; no hard delete; no real AI extraction; no vision run.

**Open for the owner (see `RISK_REGISTER.md` R-53 and R-55 to R-66):**
1. Approve or not the 1,410 platform-queue UrduMMLU drafts (approval is your decision).
2. Mark scheme: the pipeline assigns 1/3/7 while the filters offer 1/2/3/5/8/10, and marks 5, 8 and 10 match no row (R-66).
3. BIEK papers: all three are unassigned (no Part label). Split or drop the two multi-subject booklets (`DATA_SOURCES.md` §16).
4. AI provider key for real extraction (R-55, R-62), and a vision provider for `--from-image`.
5. Snapshot cap: `past_papers` is 387.9 MiB, and was dropped once this turn (R-57, R-65).

## MEGA-TURN #6 status (2026-10-10)
Stopped after Part B and A1–A3. Part C and D are blocked on PCTB (R-67). Parts E and F are partly checked and nothing was ingested. Parts G to I are not started. Details: `docs/MEGA_TURN_6_REPORT.md`.

## MEGA-TURN #6, "continue" (2026-10-10)
Part I done and verified in the browser on a verification copy. OCR for Part G done (scratch index). Library index not yet in `dev.db` (R-73). Topics and chapter classifier not run (R-74). Part E still blocked on the grade rule (B-1). Details: `docs/MEGA_TURN_6_REPORT.md`.

## MEGA-TURN 6 (autonomous), 2026-10-10
Phases 1–7 run without stops. Full report: `docs/MEGA_TURN_6_AUTO_REPORT.md`.

- **Migration `0019_mt6_auto_open_drafts` applied to `dev.db`.** Head is 0019. dev.db hash went from `7aeda9a7…` to `6fe8dec3…`. The copy test covered upgrade, downgrade, re-upgrade and a hand-archive case.
- **New drafts:** 8,073 (GSM8K_Urdu 6,222 MIT; Adaption MCQ 1,712 per-row MIT / Apache-2.0 / CC-BY-SA-4.0; UQuAD 139 CC0). 7,230 option rows. Pending drafts 9,504. Approved still 137. No drafts approved. No school_id set.
- **Browser:** `/super/review` on a copy shows the new sources and "Class unknown 8073" (`docs/evidence/auto_mt6/super-review-after-0019.png`).
- **Tests:** non-UI suite 304 passed, 1 skipped (`docs/evidence/auto_mt6/pytest_nonui_after_0019_final.log`). `test_0017_0018_round_trip_preserves_data` updated to cover 0019 down and up. Its old count (1,431) no longer held at head.
- **Not done (by rule or owner):** no approvals; no SLO tags; no Slice 9; no hard delete; no board sites; no PCTB material; no Phase 3 downloads (no open-licence educational PDFs found, and the AI provider is `offline`, so extraction is deferred anyway).
- **Open:** R-75 to R-80 in `RISK_REGISTER.md`. Most important: 1,410 UrduMMLU drafts have no options (R-77), and 8,073 drafts need a class (R-76).

## MEGA-TURN 6 (autonomous) delta run, 2026-10-11
Delta check of Phases 1–7. Full detail: `docs/MEGA_TURN_6_AUTO_DELTA_REPORT.md`.

- **New ingests: 0.** No eligible new source. The HF mirror `nassimjp/adaption-urdu-edu-cultural-reasoning` duplicates an ingested dataset (0 new stems). The IA and GitHub hits are excluded (NC, uploader-only public-domain labels, not question sources).
- **dev.db unchanged.** SHA-256 starts `6fe8dec34d8aa39d`, head 0019, pending drafts 9,504, approved 137.
- **Workspace repaired (R-81).** Restored migration 0019's data JSON (verified against a fresh upgrade: 8,073 rows, 7,230 options, zero mismatches), the builder script, the backend venv and frontend dependencies. The 256 MB raw Adaption download was not restored; it is only needed to re-run the builder.
- **Tests:** non-UI suite 304 passed, 1 skipped, no `-k` filter.
- **Screenshot:** `docs/evidence/auto_mt6/super-review-delta2.png` (pending 9,504, class unknown 8,073).
