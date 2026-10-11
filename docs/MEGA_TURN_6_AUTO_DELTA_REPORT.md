# MEGA-TURN 6 (autonomous) delta run, 2026-10-11

This run repeats the autonomous Phases 1–7 request. The full run already finished (see `docs/MEGA_TURN_6_AUTO_REPORT.md`). This is a delta check: it looks for sources that appeared since then, re-checks robots.txt, and repairs workspace damage. It ingests nothing new.

## 1. Headline

| | Before | After |
|---|---|---|
| dev.db SHA-256 (first 16) | `6fe8dec34d8aa39d` | `6fe8dec34d8aa39d` (unchanged) |
| Alembic head | 0019 | 0019 |
| Approved | 137 | 137 |
| Draft (pending) | 9,504 | 9,504 |
| Quarantined | 12 | 12 |
| New ingests this run | — | **0** (no eligible new source) |
| Migrations added | — | none |

## 2. Phase results (delta)

| Phase | Result |
|---|---|
| 1. HF | 15 unique datasets from the listed search terms. All were already assessed. The only new candidate is the mirror `nassimjp/adaption-urdu-edu-cultural-reasoning` (CC-BY-SA-4.0). Its 1,738 MCQ-shaped rows match the bank: 1,713 stems already present, and the other 25 are excluded `mod_ad_quiz` rows (10), rows with fewer than 4 options (14), and 1 with no key. Eligible new: 0. Skipped as duplicate. |
| 2. GitHub | Four searches re-run. New permissive hits are not question sources: `abdullahbutt/leben-in-deutschland-test` (German citizenship test), `laibashakil/UrduBuddy` (chatbot), `ironidesflj/ctfl-question-bank-ptbr` (CTF), and three dashboards (`wisabd/…`, `MuhammadAhmad78/…`, `lovnishverma/dte_dashboard`). Owner-listed repos unchanged. |
| 3. Internet Archive | Re-searched five terms. Results: `3rd-year-solved-past-papers` (CC-BY-NC-SA, non-commercial, skipped). `dae-gen-311-islamiat-pakistan-studies-book-preview` (uploader labels it public domain, but it is a commercial publisher's preview; skipped, see R-79). `10th-pakistan-study-model-paper-and-guess-papers-fbise` (uploader labels it public domain; PDFs are coaching-academy solved-MCQ books and FBISE-related; skipped). `pakbooks-seed-*` still excluded (R-79). `dli.pahar.*` (Digital Library of India, general old books, not question sources) skipped. Nothing downloaded. |
| 4. Websites | Robots.txt re-fetched for all 7 domains. Unchanged: khanacademypakistan, sabaq, schoolzi, taleem360, ustad360 and smartparho return 200 with no blanket disallow for generic agents. docsity returns 403 (not worked around). Terms and licence verdicts from the earlier run still apply: no open-licence ingest is possible from these sites. |
| 5. Migration | No new migration. The 0019 data file was missing from the workspace and has been regenerated (section 3). |
| 6. Organise | No new rows, so nothing to organise. |
| 7. Report | This file, plus RISK_REGISTER (R-81), DATA_SOURCES and COMPLETION updates. Screenshot below. |

## 3. Workspace repairs (logged as R-81)

The workspace snapshot dropped several files and folders from the earlier run:

- `migrations/data/0019_mt6_auto_drafts.json` (the data file migration 0019 reads). Regenerated from the 8,073 rows applied to dev.db, including all 7,230 option rows. **Verified:** a fresh upgrade to head on an empty database writes 8,073 rows and 7,230 options, with zero field or option mismatches against dev.db (`docs/evidence/auto_mt6/delta2/fresh_upgrade_head.log`). Size 17,035,184 bytes, against 17,035,116 originally. The 68-byte difference is the description text.
- `backend/expansion/mt6_auto/build_candidates.py`. Restored from the original logic. It needs the raw Adaption file re-downloaded to run again (URL in its docstring).
- `data/raw/hf/abdullah693__adaption-urdu-edu-cultural-reasoning/` (256 MB). Not restored. The applied data is in dev.db and in the 0019 JSON, so it is not needed to re-apply. It is needed to re-run the builder.
- `backend/.venv` and `frontend/node_modules` (rebuilt from the lockfiles). Playwright Chromium and its system libraries reinstalled.

## 4. Tests

Non-UI suite, no `-k` filter: **304 passed, 1 skipped** (`docs/evidence/auto_mt6/delta2/pytest_nonui.log`). dev.db hash unchanged after the run.

## 5. Screenshot

`/super/review` on a fresh copy of dev.db: Pending 9,504, Class unknown 8,073, source counts as before. File: `docs/evidence/auto_mt6/super-review-delta2.png`.

## 6. New risk

- **R-81** Workspace snapshots dropped files that migration 0019 and the docs depend on (the 0019 data JSON, the builder, and the raw Adaption download). Dev.db was not affected, because the rows were already applied. The 0019 data file is restored and verified. Mitigation: the migration test suite now loads that file at import time, so a missing file fails loudly. Keep a copy of `migrations/data/` outside the snapshot cap, and do not rely on `data/raw/` surviving between sessions.

## 7. Decisions (logged)

1. Mirror `nassimjp/adaption-urdu-edu-cultural-reasoning`: duplicate of an already-ingested dataset, zero eligible new stems. Skipped.
2. `Redgerd/roman-urdu-alpaca-qa-mix` (Apache-2.0), `Qasim522/Roman-Urdu-Parl-split` (Apache-2.0): instruction and parliamentary text, not educational questions. Skipped.
3. `oddadmix/qaari-0.1-ocr-urdu-news-dataset-small` (MIT): OCR of news text, not questions. Skipped.
4. `hassan7272/urdu-finance-qa`, `Safwanahmad619/adaption-urdu-agri-qa` (-v1): no licence. Skipped (unclear).
5. IA items labelled public domain or CC by uploaders, but hosting commercial or board-related materials, were skipped. A licence label applied by an uploader is not a grant from the rights holder (same rule as R-79).
6. No new permissive GitHub repo is a question source for this bank. Skipped.
7. No dev.db write this run. No migration 0020, since there was nothing to ingest.

## 8. Open items (unchanged)

- R-75 GSM8K answers inferred, R-76 8,073 drafts need a class, R-77 1,410 UrduMMLU drafts have no options, R-78 UQuAD passages not stored, R-79 IA labels not licences, R-80 relevance of MMLU/ARC/AQuA/CommonsenseQA items, R-81 workspace snapshot loss (new).
- Owner decisions from the full run still apply (section 10 of `docs/MEGA_TURN_6_AUTO_REPORT.md`).
