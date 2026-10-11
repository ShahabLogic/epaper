# MEGA-TURN #6 — report (2026-10-10, updated after "continue")

## Status
| Part | Status |
|---|---|
| A1 R-66 marks | **Done, closed.** Endpoint, live filter, pattern marks, approval gate. |
| A2 BIEK booklets | **Done.** `c0930349`, `908560bd` tagged `dropped_multi_subject`. Search only. |
| A3 platform queue | **Done.** 1,431 drafts pending. None approved. |
| B migrate UrduMMLU + AI drafts | **Done.** Migration 0017 and 0018 on `dev.db`. Summary API: `pending: 1431`. |
| C PCTB download | **Blocked.** Owner: request written permission, do not wait. Letter drafted. |
| D PCTB generation | **Blocked** on C. |
| E open datasets (1–8) | **Partly.** Nothing ingested. Blocker B-1 (grade rule). |
| F past papers | **Partly.** Multan: nothing outstanding. Sargodha: no listing. Bahawalpur: retry. Others 403 or unresolved. |
| G OCR and index | **OCR done, index not in `dev.db`.** See below. |
| H organize | **Partly.** Schema already has the fields. Topics and chapter classifier not run. |
| I `/question-bank` filters | **Done.** Class, subject, chapter, topic cascades, marks, type, source, board, year, live count. Verified in browser. |
| J report | This document. |

## dev.db
| | sha256 (first 16) | Rows |
|---|---|---|
| Before this turn | `ca2c4e73f41cfaed` | 149 |
| After | `7aeda9a79a7be765` (head `0018`) | 1,580 |

Unchanged in this "continue" turn. Status: approved 137, draft 1,431 (1,410 UrduMMLU + 21 AI), quarantined 12.

## Test and build evidence
- Non-UI suite (`backend/tests`, SQLite temp DB): **304 passed, 1 skipped**. Log `docs/evidence/mt5b_suite_sqlite.log`. The skip is an existing test.
- New tests: `test_question_facets.py` (5) for subjects and topics cascade, scoped reads, empty class returns `[]`, and topic filter count.
- Frontend `tsc --noEmit`: exit 0. Log `docs/evidence/mt5b_frontend_tsc.log`.
- Browser check (Playwright Chromium, verification copy of `dev.db`, never `dev.db`): `docs/evidence/ui_mt6/ui_check.py`, results `ui_check_results.json`.

## Part I: what changed
- Backend: `GET /api/questions/subjects?class_level=` and `GET /api/questions/topics?class_level=&subject=&chapter_no=`. Both use the same visibility rules as the bank.
- Frontend: class selector (1–12), subject selector (from the class), chapter (cascades from class and subject), topic (dropdown cascades from chapter). Count reads "N questions match". The marks, type, source, board and year filters were already server-side.
- Browser results on the copy:
  - Class 9: subject Physics only. Header "137 questions match". Chapter 1 gives "17 questions match".
  - Class 10 and Class 1: "no subject", 0 matches. Correct: the teacher bank shows approved rows only, and all 481 class 10 rows are drafts.
  - Topic dropdown: "All topics" only, because no row in `dev.db` has a topic yet (see R-74). The cascade is verified by the test that injects a topic.

## Part G: what is and is not done
- The 147 PDFs (144 BISE Multan, 3 BIEK) are **not on disk**. `data/raw/past_papers/` is absent, despite `refetch_mt5.log` saying 147 verified. The OCR outputs survived: `data/ocr/pages/` has 144 files, 1,021 pages. So **no re-fetch was needed** for OCR.
- The index is in the scratch DB `backend/expansion/phase_b_validation.db` (147 `pdf_files`, 1,021 `pdf_pages`).
- **`dev.db` has 0 `pdf_files` and 0 `pdf_pages`.** `/library` in the app is therefore empty. Importing the index into `dev.db` is a data import and needs your sign-off (R-73).
- Verification: the library search was checked on a copy with the index imported (screenshot `library-search.png`, "147 documents indexed").

## Part H: what is and is not done
- No schema migration was needed. `questions` already has `board`, `year`, `session`, `topic`, `chapter_no`, `source_type`, `marks`, `item_type`.
- Board and year are populated for BISE Multan 2025 (182) and BISE Multan 2026 (21). FBISE (1,278 rows) has board only, with no year. The year is not inferable from the record, so it is left blank and flagged, not guessed.
- 99 approved and quarantined rows have no board. These are authored or quarantined rows that are not board papers. Correct.
- **Not done:** topic assignment and the chapter classifier. No row has a topic (R-74). The classifier would write proposals to the review queue as drafts. It is not run in this turn.
- Marks: read from the pattern spec (A1). Un-inferable marks flagged on the review queue (existing behaviour).

## Part E and F details
- **Sabaq:** robots allows general crawling. Privacy page says all rights reserved and video copying needs written permission. Excluded (no allowed licence).
- **Khan Academy:** CC BY-NC-SA. NC is not in the allowed list. Excluded.
- **Hugging Face:** `Abdullah08/Urdu-MCQ-Exam` (MIT) has no data. `adaption-urdu-edu-cultural-reasoning` (CC-BY-SA-4.0) is mixed-domain, derived from UrduMMLU, with no grade labels. GSM8K (MIT) and `dim/grade_school_math_instructions_3k` (MIT) have no grade labels.
- **BISE Multan:** listing pages' 29 links are all in the manifest. 177 per-exam links enumerated earlier (141 fetched, 36 404). Resume has nothing outstanding; 404s not retried.
- **BISE Sargodha:** official home page has no past-paper listing. Only notices, tenders, schedules, and a Grade 11 model-paper item.
- **BISE Bahawalpur:** home page HTTP 500 on the second chunk. Retry later.
- **FBISE, Faisalabad, Gujranwala, Sahiwal:** HTTP 403. Not circumvented.
- **Rawalpindi, DG Khan:** not resolvable.

## Blockers
- **B-1 grade rule (Part E).** You approved ingesting GSM8K-style math (MIT) with an assigned grade range. GSM8K has no grade labels, and any per-item class I assign would be invented. I need one of: a fixed band (for example, all items Class 6–8 Math), a topic or step-count rule, or a decision to skip. Nothing ingested.
- **B-2 library import into `dev.db` (Part G).** Needs your sign-off. The index is ready in the scratch DB (R-73).
- **B-3 topics (Part H).** The chapter classifier needs to run on drafts and propose chapters and topics. It is not run yet (R-74). Say whether it should run now, and whether the proposals should be written to `dev.db` as drafts.

## Deviations (carried forward)
1. Governing pattern for Class 9 Physics: `PB-BISE-C9-PHY` (owner's 1/4/7 matches the superseded SLO pattern). Physics 9 alignment: owner approved.
2. 21 AI drafts tagged `source_type = "past_paper"` (R-69). Not changed.
3. AI drafts `school_id = NULL` (owner directive; scratch had them school-scoped).
4. Stem dedupe fixed to check `stem_ur` after 0017 had been applied (R-68). Result unchanged: 0 duplicates.
5. Approval gate persists the mismatch flag before the 409 (so the queue shows the reason).
6. `approve_many` is not transactional. A 409 partway leaves earlier items approved. Existing behaviour, not changed.
7. Teacher bank shows approved rows only. The 1,431 drafts are visible only in the super review queue (by design, per "no auto-approval").
8. Environments (venv, node_modules, Chromium) were rebuilt this turn. They are not persisted between turns.

## Owner decisions still open
1. PCTB: send `docs/PCTB_PERMISSION_REQUEST.md` (owner). I retry the site once a day when asked.
2. B-1 grade rule.
3. B-2 sign-off to import the library index into `dev.db`.
4. B-3 run the chapter/topic classifier now, and where its proposals land.
5. AI drafts `source_type` (R-69).
6. Bahawalpur retry (home page returned 500).

## Screenshots (verification copy, not dev.db)
- `docs/evidence/ui_mt6/question-bank-class9-default.png`
- `docs/evidence/ui_mt6/question-bank-class10.png`
- `docs/evidence/ui_mt6/question-bank-filters.png`
- `docs/evidence/ui_mt6/super-review.png`
- `docs/evidence/ui_mt6/library-search.png`

## Files changed this turn
- Backend: `app/repository.py` (subjects, topics), `app/routers/questions.py` (routes), `tests/test_question_facets.py`.
- Frontend: `lib/api.ts` (subjects, topics, encoded subject), `app/question-bank/page.tsx` (cascade, count).
- Docs: `RISK_REGISTER.md` (R-73, R-74 added; R-71, R-72 updated), `DATA_SOURCES.md` §17a, `docs/PCTB_PERMISSION_REQUEST.md`, `docs/MEGA_TURN_6_REPORT.md`.
