# OCR gate calibration (2026-10-10)

Sample: `908560bd.pdf` (74 pages, BISE Multan). Tesseract 5.5.0, `urd+eng`, `--psm 6`, 200 dpi, TSV output.
Per-page score = mean word confidence over words with conf >= 0.

| Page | Mean word conf | Content |
|---|---|---|
| 1 | 42.9 | garbled Urdu-script page |
| 6 | 34.6 | garbled |
| 21 | 78.6 | clean English |
| 41 | 39.8 | garbled |
| 71 | 86.1 | clean English |

Garbled pages (35–43 band) and clean English pages (79–86 band) separate cleanly. Gate: mean conf < 60 → `text_unavailable`.
Method note: heuristic text metrics (noise ratio, junk-token ratio) were tried and rejected; tesseract word confidence was used.

Limit: this calibration uses one paper. Full-run result: median page confidence 65.8, minimum 31.1 over 941 OCR'd pages (see `ocr_stats.json`).
Script: `calibration_conf.py`.
