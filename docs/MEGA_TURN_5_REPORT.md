# MEGA-TURN #5 — report (Phases 0 through G, 2026-10-10)

Scope: comprehensive question bank. Run order 0 → A → B → C → D → E → F → G. Stopped after G, as instructed.

Hard constraints kept:
- No draft was approved. Every new row is `draft`. The platform queue exists, but nothing was approved through it.
- No SLO tags committed. No Slice 9 work. No hard deletes. Archive only.
- No real AI extraction run (the AI provider key is still deferred). No vision run.
- No data import or reset into `dev.db`. Only the owner-approved migration was applied to it.

## 1. Status at a glance

| Item | Status | Evidence |
|---|---|---|
| 0 Pre-flight | Done | — |
| A UrduMMLU Tier A (drafts) | Done. 1,460 rows: 50 approved, 1,410 draft | `docs/evidence/mt5_urdummlu_recount_fresh.log` |
| B Past and model papers | Done, with limits. 141 BISE Multan + 3 BIEK fetched. OCR complete. Offline extraction validated. | §4 |
| C PDF library | Done. 147 documents, 144 searchable, 1,021 pages (731 ok, 290 unavailable) | `docs/evidence/mt5_recount.json` |
| D Mark search, saved searches | Done. Browser-checked with screenshots. Mark scheme inconsistent (R-66). | `docs/evidence/mark_search/` |
| E OMR sheets | Done. PDF and PNG samples. | `docs/evidence/omr/` |
| F Bulk review and platform queue (R-53) | Done. Platform queue built, tested. | §8 |
| R-59 Ustad 360 re-tag | Done. Migration 0016 applied to `dev.db` and the scratch copy. | §9 |
| BIEK class per paper | Done. All three unassigned, reported in §4.3 and `DATA_SOURCES.md` §16. | §4.3 |
| `dev.db` migration | Done. 0012 → 0016, backup taken, sha recorded. | §9 |
| G Report, gates | Done. | this file |

## 2. Test results

All runs use `pytest -p no:cacheprovider`. `dev.db` sha256 was checked before and after each run, and was unchanged during each one.

| Run | Result | Log |
|---|---|---|
| SQLite, non-UI (`tests/`, excluding `test_ui_*`) | **291 passed, 1 skipped**, exit 0 | `docs/evidence/mt5_r53_sqlite_suite.log` |
| Postgres 17.11, non-UI, fresh database `paperdesk_mt5_pg` | **291 passed, 1 skipped**, exit 0 | `docs/evidence/mt5_r53_pg_suite.log` |
| SQLite, UI on a live stack (8 browser files) | **50 passed**, exit 0 | `docs/evidence/mt5_r53_ui_sqlite.log` |
| Postgres 17.11, UI on a live stack, fresh database `paperdesk_mt5_ui_pg` | **50 passed**, exit 0 | `docs/evidence/mt5_r53_ui_pg.log` |
| **Full suite, both databases** | **341 passed, 1 skipped, of 342 collected.** Target 320+ met | — |
| Frontend | `tsc --noEmit` exit 0. `next build` exit 0, `/super/review` and `/library` and `/tools/omr` in the route list | `frontend/.next_build.log` |

Superseded logs, kept for history only: `docs/evidence/mt5_sqlite_suite.log` (269 passed, earlier), `docs/evidence/mt5_pg_suite.log` (269 passed, Postgres 16, earlier).

Notes on the runs:
- The non-UI run on Postgres used a fresh database. I dropped and recreated it and checked it had 0 tables first.
- One test was renamed after the full runs, to the owner's name `test_unassigned_model_papers_require_class_before_approval`. Its file was re-run: 11 passed.
- The UI tests need a live stack. `scripts/run_ui_tests.sh` starts the API and frontend on a fresh database. I had to run it with the backend virtualenv first on `PATH`, because the script calls `python3` and the system Python has no `uvicorn`.

New tests this turn:
- `test_ingest_guard.py` (6): `test_exclusion_list_matches_case_and_spacing_insensitively`, `test_import_skips_excluded_upstream_sources`, `test_excluded_list_is_case_insensitive`, `test_excluded_names_in_row_reads_every_source`, `test_tier_b_seed_never_attributes_ustad_rows_to_urdummlu`, `test_ustad_retag_migration_is_idempotent_and_keeps_status`.
- `test_platform_review.py` (11): including `test_super_admin_cannot_approve_a_school_draft`, `test_unassigned_model_papers_require_class_before_approval`, `test_platform_bulk_approve_holds_back_a_spot_check_sample`, `test_monthly_audit_export_is_csv_and_only_platform_actions`.
- `test_extract_unassigned.py` (5): unassigned selection, class from manifest, explicit class flag, multi-subject skip, and the write path (`test_write_path_stores_unassigned_draft_on_platform_with_note`).
- Existing and named by the owner, all passing: `test_urdummlu_ingestion_round_trip`, `test_mark_filter_returns_only_matching`, `test_saved_search_round_trip`, `test_omr_sheet_renders_correct_bubble_count`, `test_omr_sheet_matches_paper_mcq_count`, `test_bulk_approve_with_spot_check_preserves_unreviewed` (in `test_review_phase_f.py`).

**Test isolation, this turn.** Three of my new tests broke older tests because they left rows behind. A migration test inserted a Tier B-style row with no options, which failed five older tests. A platform test used `mcq` items with no options, which broke the exactly-one-correct check. Both are fixed. The migration test now runs inside a transaction that is rolled back, so it persists nothing. The platform test uses `short` items. I did not change any older test to hide a failure. The two older tests that were changed are listed in §10, because their expected values were the old attribution.

## 3. Totals (live recount, 2026-10-10)

Sources: `backend/expansion/phase_b_validation.db` (scratch copy, head `0016`), and a fresh head-`0016` database built from the raw files for the UrduMMLU check. Full output: `docs/evidence/mt5_totals_recount.json`, `docs/evidence/mt5_recount.json`, `docs/evidence/mt5_subject_totals_public.json`.

**Bank, scratch copy: 1,580 rows.**

| source_dataset / type | status | Count |
|---|---|---|
| Authored (this project) | approved | 87 |
| MBZUAI/UrduMMLU (dataset) | approved | 50 |
| MBZUAI/UrduMMLU (dataset) | draft | 1,410 |
| Past papers (BISE Multan, validation run) | draft | 21 |
| Ustad 360 (imported, quarantined) | quarantined | 12 |

**Public count, excluding quarantined: 1,568.** Class 9: 1,087 (approved and draft). Class 10: 481 (draft). Approved: 137, all class 9.

**Subjects (approved and draft, quarantined excluded).** The 12 quarantined Ustad rows are class 9 Physics. Earlier totals that included them were wrong.
- Class 9: Islamiat 210, Physics 169, Urdu 113, Computer Science 96, Pakistan Studies 69, General Science 68, Mathematics 61, Economics 49. Others are in the evidence file.
- Class 10: Islamiat 144, Pakistan Studies 44, Urdu 39, Physics 38, Mathematics 33, Chemistry 27, General Science 26, Computer Science 26.

**UrduMMLU, fresh head-`0016` ingest from raw files.** Considered 1,691 CSV rows. Excluded upstream (Ustad 360) 48. Unusable (professional studies) 183. Added 1,460, all `draft`. Upstream split of the 1,460: FBISE 1,278, BISE Multan 2025 182. Class split: class 9 979 (50 approved, 929 draft), class 10 481. Full-file rows naming Ustad 360: 11,116 (counted, not logged).

**UrduMMLU licence line** (`/licenses`, owner's format): `UrduMMLU — 1,460 total (50 approved, 1,410 pending review). CC-BY-4.0.` The 12 Ustad rows are no longer counted under UrduMMLU.

**Review queues.** Platform queue (`school_id IS NULL`, draft): **1,410**, all UrduMMLU, all class 9 or 10. Flagged as unassigned: 0. School queue (school-scoped pending drafts): **21**, the BISE Multan past-paper drafts.

## 4. Past papers and model papers (Phase B)

### 4.1 Fetch and clearance
- BISE Multan: `robots.txt` allows all paths except `/wp-admin/`. Rate limit 1 request per 2 seconds per domain.
- Drive, under the owner's narrow clearance: 177 links found. **141 fetched.** 36 returned HTTP 404 and were not retried, per the owner's rule.
- BIEK model papers (`biek.edu.pk`, owner-cleared): **3 fetched.**
- BISE Attock: dropped after one retry. Not retried, per the owner.
- Three BISE Act / Rules / Regulations PDFs were fetched. They are legal texts, not papers. Excluded from the library and from extraction.
- Restoration this turn: the workspace snapshot had dropped `data/raw/past_papers/` (147 files). I re-fetched all 147 from the manifest using the cleared URLs (`scripts/fetch_past_papers.py --from-manifest`, 147 verified, 0 failed, `data/raw/refetch_mt5.log`). The three BIEK PDFs were copied into `data/raw/model_papers/`. Each copy's sha256 matches its `pdf_files` row.
- Size: `data/raw/past_papers/` is **387.9 MiB (406.8 MB)**, measured with `du -sb`. The earlier "389 MB" was not measured and is withdrawn.

### 4.2 OCR (complete, not re-run)
- Tesseract 5.5.0, `urd` + `eng`, 200 dpi, PSM 6, per-word confidence. Pages with a usable text layer use the PDF text.
- Gate: mean word confidence ≥ 60 → `ok`. Below → `text_unavailable`, not indexed and not searched.
- **1,021 pages: 941 OCR, 80 text layer. 731 `ok`, 290 `text_unavailable`.** Log `docs/evidence/ocr/ocr_run.log`, stats `docs/evidence/ocr/ocr_stats.json`.
- The gate was calibrated on one paper (R-54). Recalibrate on a second Urdu-heavy paper before relying on it.

### 4.3 BIEK model papers: class per paper, from the header

Rule (owner, binding): "Part I" → 11; "Part II" → 12; no part → **unassigned**. Unassigned drafts stay `draft` with a `source_note`, land in the platform queue with a flag, and cannot be approved without a class (HTTP 400).

**Result: none of the three papers carries a Part I or Part II label, so all three are unassigned.**

| File | Pages | Title and label as read | Class | Dry run |
|---|---|---|---|---|
| `c0930349.pdf` | 82 | Board of Intermediate Education, Karachi, "HSC Annual Examinations 2026". A booklet of subject papers labelled Paper-I / Paper-II. No Part label. Multi-subject. | unassigned | Skipped: subject not identified |
| `a3cd2a04.pdf` | 4 | Single-subject Mathematics paper, 2026. No title line in the text. "Mathematics-II" appears only in the file name. | unassigned | Selected as unassigned. Offline provider: 0 drafts |
| `908560bd.pdf` | 74 | Karachi board circular (2016): "Model Question Papers for HSC PART-I & PART-II Annual Examinations 2017". Covers both parts. Multi-subject. | unassigned | Skipped: subject not identified |

Dry run result (`backend/expansion/biek_dryrun_unassigned/summary.json`): 1 selected, 2 skipped.

**Corrections to earlier notes.** The earlier dry run (`backend/expansion/biek_dryrun/summary.json`) recorded c0930349 as "subject not identified", a3cd2a04 as "class not identified", and 908560bd as "subject not identified". My notes had those reasons swapped. Those are the saved reasons.

**Deviation.** The earlier model-paper validation (`docs/evidence/model_paper_sample/`) passed `--class-level 11` for a3cd2a04 by hand. That broke the rule that class comes from the header alone. It stored 0 drafts, so no row carries class 11. The old evidence is kept as it was. The rule is now enforced in code.

**Code (CLI).** `scripts/extract_past_papers.py` now selects a paper with no class in its header as **unassigned**: `class_level = 0` (sentinel, see §10), `school_id = None`, `source_note = "Class level unknown — assign before approval."`. Multi-subject papers are still skipped. The prompt says "an unspecified class" instead of "Class 0" for this sentinel, in both the generator and the judge prompts (`app/ai/validation.py: class_label`). The prompt text for classes 9–12 is unchanged. Tests: `backend/tests/test_extract_unassigned.py`.

**Library.** `pdf_files.class_level` stays NULL for the three BIEK rows. That is the honest value for an unassigned paper.

### 4.4 Extraction and validation (offline provider only)
- Dry run over all selectable papers (earlier): 102 selectable, 42 skipped.
- 10 BISE Multan class 9 papers with `--class-level 9`: **21 drafts**, 2 rejected by the pipeline's own checks, 6 papers skipped. All 21: `status='draft'`, `source_type='past_paper'`, board, year, and `source_url` stored. Evidence: `docs/evidence/past_paper_sample/summary.json`.
- The offline extractor is deterministic, not a language model. It tests plumbing and provenance, not question quality (R-55).
- Not run: the real extraction batch (needs an AI provider key), and the vision run (`--from-image`, built and refuses to run without a vision provider).

## 5. PDF library (Phase C)

- Tables: `pdf_files` (sha256, source_url, local_path, board, class, subject, year, session, doc_type, page count, excluded reason) and `pdf_pages` (text, status, confidence, text source). Migrations `0014`, `0015`.
- **Live recount** (`docs/evidence/mt5_recount.json`): 147 unique files on disk, 147 index rows, 0 orphans, 0 missing. Doc types: 144 past paper (incl. the 3 legal texts), 3 model paper. Excluded: 3 legal texts. **Searchable documents: 144** (141 BISE Multan, 3 BIEK). Pages: 731 `ok`, 290 `text_unavailable`.
- Search: SQLite uses an FTS5 table. Postgres uses ILIKE over `ok` pages only. Results show page number and a snippet, and link to the **original PDF** (authenticated). Never to OCR text.
- `/library` page: search in Urdu or English, filters for class, subject, board, year and document type.
- Path safety: a PDF whose stored path resolves outside the library root returns 404 (`test_pdf_route_refuses_paths_outside_the_library`).
- Samples (`docs/evidence/pdf_library/search_samples.json`): "Ohm" 11 pages, "force" 34, "Physics" 17, "motion" 18, "Chemistry" 62, "Pakistan" 108, "سوال" 138. The Urdu word for physics returns 0. That is an OCR limit, not a verified gap in the search.
- Model papers live in `data/raw/model_papers/` with `doc_type='model_paper'`, a separate index prefix.

## 6. Mark-based search (Phase D)

- `Question.topic` added (migration `0015`). `marks`, `item_type`, `chapter_no`, `source_type`, `board`, `year` and `session` already existed.
- `/api/questions/page`: filters for marks (1, 2, 3, 5, 8, 10), item type, source type, board, year, topic, SLO, `include_past` and `include_model` (both default on). The count and the page share one filter builder, so filters survive pagination.
- `/question-bank`: all the above, plus a "My Search" bar to apply or save a search. Saved searches (`/api/saved-searches`): personal, or school-scoped. Another school's searches return 404. Archive, never delete.

**Browser check (live stack, `scripts/capture_mark_search.py`).** Stack: API on 8001 and frontend on 3001 with a fresh demo database (137 seeded rows, not the Phase B bank).

API counts, every page walked (`docs/evidence/mark_search/counts.json`):

| marks | rows |
|---|---|
| 1 | 114 |
| 2 | 23 |
| 3 | 0 |
| 5 | 0 |
| 8 | 0 |
| 10 | 0 |

Each returned row carries exactly the requested mark. Totals across marks equal 137.

Screenshots:
- `docs/evidence/mark_search/01-question-bank-all-marks.png`
- `docs/evidence/mark_search/02-question-bank-marks-2.png`: "Class 9 Physics · 23 matching". Only the mark 2 box is ticked.
- `docs/evidence/mark_search/03-question-bank-marks-5-empty.png`: the empty state for mark 5, since no row in the bank carries it.

**Finding: the mark scheme is inconsistent with the filters (R-66).** The pipeline sets marks by item type: mcq 1, short 3, long 7 (`app/ai/pipeline.py`). The authored seed uses 1 and 2. The Phase B bank has only 1 and 2. Mark 7 is produced but is not offered by the filter. Marks 5, 8 and 10 match no row, so those filters return 0. I did not change the mark scheme, because it is your decision.

## 7. OMR sheets (Phase E)

- `POST /api/papers/{id}/omr-sheet`: tenant-scoped, teachers only. Standalone builder: `POST /api/tools/omr-sheet?questions=N` (1–100), and `/tools/omr`.
- Options: `format=pdf|png`, `choices=4|5`, student block on or off, bubble style `circle`, `circle_letter` or `filled_oval`.
- Header: school, exam name, date, paper code. Footer: page number. No client-side JavaScript in the sheet.
- Bubble counts are read back from the rendered PDF, not from the code. The 20-question, 4-choice sample has 80 MCQ bubbles, plus the roll-number grid when the student block is on (140 in total). The 40-question, 5-choice filled-oval sample has 200.
- Samples: `docs/evidence/omr/omr_sample_20q_4choice.pdf` and `.png` (student block on, circle style); `docs/evidence/omr/omr_sample_40q_5choice_filled.pdf` (filled oval, student block off).
- Limit: one page, so at most 100 questions. More needs a second sheet, which is not built.

## 8. Bulk review and the platform queue (Phase F, R-53)

**School queue** (`/admin/review`): paginated 25 a page. Filters by batch, source type and board. Bulk approve holds back a random spot-check sample (`spot_check_n`, optional `seed`). Batches at or above the threshold (default 20) must hold back at least one sample. A bulk approve with no filter is refused. Bulk reject needs at least one filter and a reason of 5–300 characters, and archives. Every bulk action writes one audit row. Test: `test_bulk_approve_with_spot_check_preserves_unreviewed`.

**Platform queue** (R-53, owner binding). SuperAdmin acts on global content through `PlatformScope`. No new role, and no per-school copies.
- `/super/review` lists `school_id IS NULL` drafts, filtered by source dataset, source type, subject and class.
- Bulk approve is **the same implementation** as the school queue (`apply_bulk_approve` in `review_bulk.py`). It has the same spot-check holdback. Nothing is duplicated.
- SuperAdmin is read-only on school-scoped content. A school draft returns 404 on the platform queue, and cannot be approved through any route (`test_super_admin_cannot_approve_a_school_draft`).
- An unassigned draft (class outside 9–12) cannot be approved. The API returns 400 until a class is set (`test_unassigned_model_papers_require_class_before_approval`). The queue flags it.
- Audit rows carry `scope="platform"`. Monthly audit CSV: `GET /api/super/review/export-audit`.
- `/super` has a card: "Platform review queue — N pending" (1,410 now).

Not built as specified: "bulk reject by confidence". `Question` has no confidence field. Reject uses source type, board and batch.

## 9. Ustad 360 re-tag (R-59) and the `dev.db` migration

**R-59 (owner binding).** Migration `0016_ustad_retag_source_note` re-tags the 12 Ustad 360 rows: `source_dataset` becomes `Ustad 360`, `status` stays `quarantined`, `source_note` becomes "Upstream: Ustad 360 (commercial, excluded from public counting)." No rows deleted. The importer skips every excluded upstream (`EXCLUDED_UPSTREAM_SOURCES`: Ustad 360, Ustad360, ustad360; case-insensitive) with a log line. The seed no longer attributes Ustad rows to UrduMMLU.

**`dev.db` migration (owner approved; backup first).**

| Step | Result |
|---|---|
| Backup | `backend/backups/dev_before_mt5_0016_20261010-143448.db` |
| sha256 before | `1aa3c7cc6bc3bcdcaa76deccee269b385a3a884cfad4f8fdc901d07958c560a7` |
| Backup sha256 | `1aa3c7cc6bc3bcdcaa76deccee269b385a3a884cfad4f8fdc901d07958c560a7` (matches) |
| Command | `ALEMBIC_DATABASE_URL=sqlite:////home/user/backend/dev.db alembic upgrade head` |
| Result | head `0012` → `0016_ustad_retag_source_note` |
| sha256 after | `ca2c4e73f41cfaed88e83687388ea5eb281ab899562084c4728e6a7e8fee823b` |
| Rows | `questions` 149 before, 149 after |
| Ustad rows after | 12: `source_dataset='Ustad 360'`, `quarantined`, tier B, the exact note |
| Tables | 24 → 27 (`pdf_files`, `pdf_pages`, `saved_searches`) |
| Side effect | Migration 0013 (applied as part of the chain) relabelled the 50 approved UrduMMLU rows from `past_paper` to `dataset`, as designed |

The post-migration sha256 is the new baseline. The suite runs confirm `dev.db` was not written during the tests. No data import or reset went into `dev.db`.

## 10. Deviation log (MEGA-TURN #5)

1. **Unassigned sentinel.** `Question.class_level` is NOT NULL, so an unassigned paper uses `class_level = 0`. The gate treats any value outside 9–12 as unassigned. The owner's wording was NULL. Recorded.
2. **Unassigned prompt wording.** The generator and judge prompts say "an unspecified class" for the sentinel, not "Class 0". Classes 9–12 are unchanged.
3. **Operator class in an earlier validation.** The earlier model-paper run passed `--class-level 11` for a3cd2a04. That broke the header rule. 0 drafts stored. Kept as evidence, flagged here.
4. **Corrected dry-run reasons** for the three BIEK papers (§4.3).
5. **Licence and takedown tests changed to the R-59 contract.** The UrduMMLU licence count moved 62 → 50. The takedown test now says the dataset covers only its own rows, not the Ustad rows. Both were written against the old attribution.
6. **Test isolation fixes, this turn.** A migration test and a platform test left rows that broke older tests. Fixed in the new tests only (§2).
7. **Environment: Postgres 17.11, not Postgres 16.** Docker is not accessible, so the earlier Postgres 16 container is gone. The sandbox has no Postgres at the start of this turn. I installed PostgreSQL 17 with apt and set the `postgres` password from the existing secret file. The earlier runs (Postgres 16) remain in `docs/evidence/` as history.
8. **Playwright and Chromium installed** in `backend/.venv`, with system libraries via `playwright install-deps`. This made the 50 UI tests runnable.
9. **Snapshot restore.** `data/raw/past_papers/` (147 files) and `data/raw/model_papers/` (3 copies) were missing at the start of this turn. Re-fetched from the manifest and copied, and verified by sha256.
10. **UrduMMLU attribution in `ATTRIBUTION.md` corrected.** The earlier composition (FBISE 1,460 and BISE Multan 231) did not match the file. Live: CSV FBISE 1,459 and BISE Multan 232. Ingested: FBISE 1,278 and BISE Multan 182.
11. **Size corrected.** `past_papers` is 387.9 MiB (406.8 MB), not 389 MB (`DATA_SOURCES.md` §14, `RISK_REGISTER.md` R-57).
12. **Public subject totals exclude the 12 quarantined Ustad rows.** The earlier "Physics 181" included them. The correct approved-plus-draft figure is 169.
13. **Migration 0013 side effect on `dev.db`.** The 50 approved UrduMMLU rows were relabelled `past_paper` → `dataset`. This is part of the approved migration chain.
14. **Extraction does not guess a class.** A paper with no class in its header is unassigned, not skipped, and gets `school_id = None`. A class from the manifest or an explicit flag is used as before.
15. **OCR engine.** Tesseract is called directly, not through `ocrmypdf`, because `ocrmypdf --sidecar` does not keep per-word confidence, which the gate needs.
16. **OCR gate calibrated on one paper** (R-54).
17. **Model-paper "index prefix"** is the local path prefix `raw/model_papers/`, with files copied, not moved.
18. **Bulk reject by confidence not built.** `Question` has no confidence field.
19. **Bulk approve threshold.** A batch at or above the threshold must keep a spot-check sample. Below it, no sample is required.
20. **Draft queue** sits above the flag queue on `/admin/review`, not as a tab.
21. **No class 11–12 BISE papers** in the manifest.
22. **Mark scheme inconsistent** with the filters (R-66). Not changed.

## 11. Owner decisions needed

1. **Approve or not.** The platform queue holds 1,410 UrduMMLU drafts, all pending. Nothing is approved. Approval is yours to make, through the platform queue.
2. **Mark scheme (R-66).** Align the pipeline (mcq 1, short 3, long 7) to the filter choices (1, 2, 3, 5, 8, 10), or change the filters. Until then, mark counts are not the board's mark scheme.
3. **BIEK papers.** None has a Part label, so all three are unassigned. Decide: split `c0930349` and `908560bd` by subject, or drop them. Confirm whether `a3cd2a04` waits for an AI provider.
4. **AI provider key** for real extraction (deferred, R-55) and a **vision provider** for `--from-image` (built, not run).
5. **Model-paper class.** If any BIEK paper should be class 11 or 12, tell me which paper and which class. Per the rule, the header alone does not give one.
6. **Snapshot cap (R-57, R-65).** `past_papers` is 387.9 MiB. It was dropped once this turn. Rebuild with `scripts/fetch_past_papers.py --from-manifest`.

## 12. Evidence index

- Tests: `docs/evidence/mt5_r53_sqlite_suite.log`, `docs/evidence/mt5_r53_pg_suite.log`, `docs/evidence/mt5_r53_ui_sqlite.log`, `docs/evidence/mt5_r53_ui_pg.log`
- Recounts: `docs/evidence/mt5_recount.json`, `docs/evidence/mt5_totals_recount.json`, `docs/evidence/mt5_subject_totals_public.json`, `docs/evidence/mt5_urdummlu_recount_fresh.log`
- Migration: `backend/backups/dev_before_mt5_0016_20261010-143448.db`
- Mark search: `docs/evidence/mark_search/` (3 screenshots, `counts.json`)
- OMR: `docs/evidence/omr/`
- OCR: `docs/evidence/ocr/`
- Library: `docs/evidence/pdf_library/`
- BIEK: `backend/expansion/biek_dryrun/` (earlier), `backend/expansion/biek_dryrun_unassigned/` (current), `docs/evidence/model_paper_sample/` (earlier, flagged)
- Validation drafts: `docs/evidence/past_paper_sample/summary.json`
- Frontend build: `frontend/.next_build.log`
