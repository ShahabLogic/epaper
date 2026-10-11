# Past-paper and model-paper extraction (MEGA-TURN #5, Phase B)

Status: **built and validated offline. Not run against a real AI provider.** The owner deferred the
real provider until a key is set. No vision model has been sent any page image.

## What the pipeline does

Board past papers and board model papers go through the existing AI generation pipeline
(`backend/app/ai/pipeline.py`, `run_generation`). The paper's text is the grounding passage. Each
run produces draft questions. Every draft lands in the school's review queue at `/admin/review`
(the "Drafts awaiting review" section). **Nothing is approved automatically.**

Each draft is relabelled after the run with the paper's own metadata:

| Field | Value |
| --- | --- |
| `source_type` | `past_paper` (board paper) or `model_paper` (board or BIEK model paper) |
| `board` | from the manifest, e.g. `BISE Multan`, `BIEK` |
| `year`, `session` | from the manifest |
| `source_url` | the URL the paper was fetched from (kept for every draft) |
| `status` | `draft` |

The AI generation record keeps the pipeline's own provenance (`source_type='ai'` on the
generation row, rejections, judge verdicts).

## Two modes

The CLI is `scripts/extract_past_papers.py`.

### `--from-text` (default, the only mode that runs today)

The passage is the **OCR text layer** of the paper:

1. Each paper's OCR output is read from `data/ocr/pages/<sha8>.json`, which is produced by
   `scripts/ocr_past_papers.py` (Tesseract `urd+eng`, 200 dpi, PSM 6). A page is used only if it
   passed the confidence gate (mean word confidence ≥ 60). Other pages are `text_unavailable` and
   are not used.
2. A paper with fewer than 200 characters of usable text is skipped with the reason
   `no usable text (OCR gate or image-only)`.
3. A paper whose subject cannot be identified is skipped with `subject not identified`. The
   subject comes from the manifest, or from the OCR text when the manifest has none. A text with
   several subject names is treated as unidentified.

### `--from-image` (built, not run)

The intended mode once a vision provider is configured. Page images (rendered with PyMuPDF) go to
a vision-capable provider, which reads the page directly and avoids OCR errors on Urdu.

The current implementation refuses to run. It exits with code 2 and writes
`status: not_run_no_provider` to the evidence file when `AI_VISION_PROVIDER` is unset. When the
variable is set, it still refuses (`not_run_provider_not_implemented`), because no vision provider
class is included yet. The mode exists so the CLI surface, the evidence format and the docs are
settled before a key is available.

## Safety rules

* **Dry run by default.** Without `--write`, the CLI selects papers, prints counts and skips,
  and writes nothing.
* **`--write` refuses `dev.db`.** Set `DATABASE_URL` to a scratch copy for validation runs.
* **`--write` needs `--actor-email`**, a real teacher account in the target school. Drafts are
  tenant-scoped to that school.
* **Class comes from the paper's header, never from a guess.** A paper with no class in the
  manifest and no `--class-level` is processed as an **unassigned** paper: `class_level = 0` (the
  sentinel, because `class_level` is NOT NULL), `school_id = None` (platform content), and
  `source_note = "Class level unknown — assign before approval."`. The platform review queue
  (`/super/review`) flags it, and approval returns HTTP 400 until a class is set. A paper that is
  multi-subject (no single subject can be named) is still skipped, with a reason.
  For BIEK model papers, "Part I" means class 11, "Part II" means class 12, and no part label means
  unassigned (`DATA_SOURCES.md` §16).
* **No auto-approval.** Drafts stay `draft` until a teacher or school admin approves them. Bulk
  approve keeps a spot-check sample as draft (see `/admin/review`).
* **Source discipline.** Only papers that came through the cleared-source process are in the
  manifest (`DATA_SOURCES.md` §12 and §14). Answer keys and scheme documents are not extracted as
  question papers.

## Usage

```bash
# dry run: what would be processed, and what is skipped (writes nothing)
backend/.venv/bin/python scripts/extract_past_papers.py --from-text --subject Physics --class-level 9 --limit 10 \
    --evidence-dir docs/evidence/past_paper_sample

# validation run on a scratch database (offline provider only)
DATABASE_URL=sqlite:////home/user/backend/expansion/phase_b_validation.db \
backend/.venv/bin/python scripts/extract_past_papers.py --from-text --write --actor-email <teacher@school> \
    --subject Physics --class-level 9 --limit 10 --count 5 --evidence-dir docs/evidence/past_paper_sample

# the vision mode: refuses until a provider is configured
backend/.venv/bin/python scripts/extract_past_papers.py --from-image
```

Options: `--sha <prefix>` (repeatable) selects papers; `--item-type mcq|short|long`;
`--count N` draft items per paper (default 5); `--manifest` (default
`data/raw/past_papers_manifest.jsonl`).

## Evidence

Each run writes `summary.json` to `--evidence-dir`: the mode, the provider name, the papers
selected and skipped with reasons, and per paper the draft codes, rejections and status.

## Where the questions go next

1. `/admin/review` → "Drafts awaiting review". Filter by batch, source type or board.
2. Approve, or bulk-approve with a spot-check sample.
3. Approved questions appear in `/question-bank` with the `Board past paper` or `Model paper`
   badge, and are filtered by the include-past and include-model checkboxes.

## Known limits

* The offline provider is a deterministic extractor over the passage (`OfflineProvider`), not a
  language model. Its drafts validate the plumbing (provenance, tags, review routing, grounding
  checks) and not the quality of the questions. A real provider is needed for question quality.
* OCR text of Urdu pages is noisy. Grounding checks in the pipeline reject items that are not
  supported by the passage, but a noisy passage yields fewer usable drafts.
* Classes 11 and 12 have no papers in the manifest yet.
