# MEGA-TURN 6 (autonomous) report, 2026-10-10

Autonomous run, no approval stops. Every decision is logged below. A failed phase would have been logged and the run would have continued. No phase failed outright.

## 1. Headline

| | Before | After |
|---|---|---|
| dev.db SHA-256 | `7aeda9a79a7be765eaa212048fd907a2f5315fd2192949af0cb185cf2a7577ab` | `6fe8dec34d8aa39db19c59f35deee94556040b733e72a33306110f91846a95a6` |
| Alembic head | 0018 | 0019 |
| Questions total | 1,580 | 9,653 |
| Approved | 137 | 137 |
| Draft (pending) | 1,431 | **9,504** |
| Quarantined | 12 | 12 |
| Options rows | 248 | 7,478 |

Pre-run backup: `backend/backups/dev_before_mt6_auto_20261010-181938.db` (hash matches the "before" value).

## 2. Phase outcomes

| Phase | Outcome |
|---|---|
| 1. HF datasets | **Done.** 2 datasets ingested: GSM8K_Urdu (MIT) and the Adaption MCQ rows (per-row MIT, Apache-2.0, CC-BY-SA-4.0). Rest skipped (section 4). |
| 2. GitHub | **Done.** 1 ingested: UQuAD (CC0). The owner-listed repos were checked: NSCT-Preparation skipped (scope), UQA, Test-Maker and Quizify have no licence, AceMed_AI and SindhAI not found. GitHub search (4 queries): css-mpt-prep and Urdu-Q-A-System skipped. Others unlicensed. |
| 3. Internet Archive | **Done, nothing downloaded.** Five searches run, plus an open-licence filter. The only CC-BY-SA hits are the 202 `pakbooks-seed-*` items, which host official FBISE and PCTB textbooks and Cambridge papers. Excluded (R-79). No open-licence educational PDFs found. OCR not run. AI provider is `offline`, so extraction is deferred anyway. |
| 4. Website robots and terms | **Done, nothing ingested.** Robots: khanacademypakistan, sabaq, schoolzi, taleem360, ustad360, smartparho allowed for generic agents. Docsity robots returned 403, not worked around. Terms: schoolzi, taleem360 and smartparho not open. Khan Academy and Sabaq excluded by owner. Ustad 360 on the exclusion list. |
| 5. Migration 0019 | **Done.** Tested on a copy (upgrade, downgrade, re-upgrade, hand-archive case), then applied to dev.db. |
| 6. Class, subject, marks, source_type | **Done with two deviations** (section 5). |
| 7. Report and docs | **Done.** This report, `RISK_REGISTER.md` (R-75 to R-80), `DATA_SOURCES.md`, `COMPLETION.md`. `/super/review` screenshot. Non-UI tests pass. |

## 3. Ingestion counts

Built from raw files, before dedupe (`backend/expansion/mt6_auto/build_report.json`):

| Source | Built | Kept (after dedupe) | Licence (per row) |
|---|---|---|---|
| PuristanLabs1/GSM8K_Urdu | 6,222 | 6,222 | MIT |
| abdullah693/adaption-urdu-edu-cultural-reasoning (MCQ rows) | 1,713 | 1,712 | MIT 1,212 · Apache-2.0 225 · CC-BY-SA-4.0 275 |
| ahsanfarooqui/UQuAD | 139 | 139 | CC0-1.0 |
| **Total new drafts** | **8,074** | **8,073** | |

Adaption breakdown kept: `cais/mmlu` 1,056 · `aqua_rat` 225 · `commonsense_qa` 156 · `arc_easy` 140 · `arc_challenge` 135 (sum 1,712). One MMLU row was a duplicate inside the batch.

Dedupe: stem_en OR stem_ur, normalised (NFKC, Arabic/Persian yeh and kaf folded, Arabic digits folded, punctuation and whitespace collapsed). Checked against every existing row, any status. 0 collisions with the bank. Self-test passed.

## 4. Skips and reasons

GSM8K_Urdu: 143 skipped. 140 had no final `<<…=value>>` annotation, and 3 had a non-numeric final value.

Adaption: MCQ-shape or source filter applied first. 12,766 rows not MCQ-shaped. Non-open sources (`urdu_poetry`, `urdu_alpaca_yc`, `rekhta_shayari`, `islamqa_en`, `urdu_grammar`, `gsm8k`, `alpaca_urdu_xh`, `urdu_instruct`, `competition_math`, `pakistan_studies`) were excluded by the open-licence list. Of these, `mod_ad_quiz` (220 MCQ-shaped) was excluded for having no declared licence. Fewer than 4 options: 14. Key not found: 1. The per-source counts in the report are not all "unlicensed" reasons: many are just "not in the open list", which is correct because the list is explicit.

UQuAD: no skips. The file has 139 question entries, the README claims 499 (R-78).

Phase 1 HF skips, Phase 2 GitHub skips and Phase 4 site skips are listed in `DATA_SOURCES.md`.

## 5. Decisions made (logged)

1. **Class unassigned, not invented.** None of the new sources has grade metadata. `class_level = 0` is the bank's existing "unknown" convention (the review queue treats any value outside 9–12 as unassigned and blocks approval). I did not assign classes 1–8 for GSM8K and did not invent 9–12 for the others.
2. **GSM8K grade range (B-1).** Applied your MEGA-TURN #6 rule: math sources with an assigned grade range. Recorded as `tags.grade_range = "1-8"`, with `class_level 0`. The grade range is not a class. This partly resolves B-1; the class policy is still open (R-76).
3. **Final answer for GSM8K.** Taken from the last `<<expr=value>>` annotation. The full worked solution is stored with it. Basis recorded in `tags.answer_basis`. Not verified against an upstream answer field (R-75).
4. **Per-row licence.** Each Adaption row carries its upstream licence (MIT, Apache-2.0, CC-BY-SA-4.0), not the dataset licence. The adaptation as a whole is CC-BY-SA-4.0. Recorded in `attribution_text`.
5. **Tier A** for open-licensed rows, matching the UrduMMLU precedent. Tier B is out of scope and off by default.
6. **Phase 5 scope.** Migration 0019 adds only the new ingests. The 1,410 UrduMMLU and 21 AI drafts were already in dev.db from migration 0017. Re-copying them would duplicate them. Verified before the migration.
7. **Dedupe covers all statuses**, not just non-drafts. Stricter than 0017.
8. **Reviewer decisions survive re-migration.** The downgrade appends " [downgraded]" to marker rows. Only those rows are restored by an upgrade. A row a reviewer archives by hand keeps no suffix, so it is not revived. Tested.
9. **Phase 3 downloads.** None. Your rule is to skip unclear licences. The only labelled hits were excluded (R-79).
10. **UQuAD context not stored.** Only Q and A. Paragraph licences not verified (R-78).
11. **Excluded from the Phase 1 list:** English `openai/gsm8k`, deferred (not in the Phase 1 list).

## 6. Deviations from the brief

- **Phase 6 topic.** Brief said "topic 0 if unknown". `topic` is a free-text string. Storing "0" would appear as a topic in the filter dropdown. Stored as `NULL` instead. Chapter is `0` as specified.
- **Phase 6 class.** Brief said "infer class from metadata where present". None present, so `class_level 0` (section 5.1), not an assigned class.
- **Chapter proposals.** The chapter and topic classifier (Part H, B-3) was not run. No proposals exist. Nothing auto-assigned.
- **Pending total.** Brief said "1,410 UrduMMLU, 21 AI and new ingests" would be copied by 0019. The first two were already in dev.db, so only the new ingests were copied (section 5.6).

## 7. Verification

- Migration upgrade and downgrade on a copy, then applied to dev.db. Log: `docs/evidence/auto_mt6/mig0019_copy_upgrade1.log`, `mig0019_devdb_upgrade.log`.
- Checks on dev.db: 8,073 new drafts, 7,230 options, every new MCQ has exactly one correct option, `school_id` NULL on all 9,504 drafts, `class_level 0` on all 8,073 new rows, approved still 137.
- Non-UI tests: 304 passed, 1 skipped (`docs/evidence/auto_mt6/pytest_nonui_after_0019_final.log`). The round-trip test was updated to cover 0019 (down, then up). The failing `-k` filter runs were an artifact of my filter: it matched "requires", which deselected a test that another test depends on. The suite without the filter passes.
- dev.db unchanged by the test run (hash rechecked after the suite).
- `/super/review` on a copy of dev.db after 0019: pending 9,504, class unknown 8,073, source counts match. Screenshot: `docs/evidence/auto_mt6/super-review-after-0019.png`.
- Running processes on 8001 (API) and 3000 (Next) used the copy `/tmp/mt6_mig/ui_copy.db`, not dev.db.

## 8. Board and PCTB rules

No board website URL was requested in this run. No PCTB textbook or question content was copied. The IA set holding FBISE and PCTB textbooks was excluded (R-79). No paid or licensed content was ingested. No CAPTCHA bypass or proxy. robots.txt was respected where fetched. Docsity 403 was not worked around.

## 9. New risks (R-75 to R-80)

- **R-75** GSM8K final answers are inferred from annotations, not read from an answer field.
- **R-76** 8,073 drafts have no class. Pending is 9,504. No bulk class-assign action exists.
- **R-77** The 1,410 UrduMMLU drafts from 0017 have no options rows. Review shows no answer choices. Found during this run. Not fixed here; needs sign-off.
- **R-78** UQuAD questions need a passage. README says 499, file has 139.
- **R-79** IA `pakbooks-seed-*` labels are not licences (202 items).
- **R-80** MMLU, ARC, AQuA and CommonsenseQA items are not Pakistani curriculum.

## 10. Owner decisions needed

1. Class policy for the 8,073 unassigned drafts, and whether grades 1–8 (GSM8K) stay out of the 9–12 bank.
2. Sign-off to repair options for the 1,410 0017 UrduMMLU drafts (R-77).
3. Whether to keep the UQuAD 139 items (R-78) and the MMLU and general-knowledge items (R-80).
4. Whether to act on the IA `pakbooks-seed` set (R-79).
5. Still open from earlier: B-2 library import, B-3 classifier, PCTB permission letter, Bahawalpur retry.

## 11. Files

- Migration: `backend/migrations/versions/0019_mt6_auto_open_drafts.py`. Data: `backend/migrations/data/0019_mt6_auto_drafts.json` (17 MB).
- Builder: `backend/expansion/mt6_auto/build_candidates.py`. Report: `backend/expansion/mt6_auto/build_report.json`.
- Raw: `data/raw/hf/`, `data/raw/github/`. (IA: none downloaded.)
- Evidence: `docs/evidence/auto_mt6/`.
- Docs: `RISK_REGISTER.md`, `DATA_SOURCES.md`, `COMPLETION.md`.
