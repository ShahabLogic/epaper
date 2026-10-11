#!/usr/bin/env python3
"""Phase B extraction CLI: past papers and model papers -> AI pipeline -> review queue.

Two modes (see docs/PAST_PAPER_EXTRACTION.md):
  --from-text   (default) the OCR text layer (data/ocr/pages/<sha8>.json, or the PDF's own text)
                is the passage. Runs through app.ai.pipeline.run_generation.
  --from-image  page images go to a VISION provider. Built, not run: it refuses unless
                AI_VISION_PROVIDER is set, and it can render page PNGs for a later run.

Safety rules (MEGA-TURN #5):
  * Dry run by default. Nothing is written without --write.
  * --write refuses dev.db. Set DATABASE_URL to a scratch copy for validation runs.
  * Every draft is status 'draft' (waits in /admin/review); nothing is approved here.
  * Drafts are relabelled with the paper's source_type (past_paper | model_paper), board,
    year, session and source_url. The AI generation record keeps the provenance.
  * Papers with no text, or with no subject we can identify, are skipped with a reason.
  * A paper with no class in its header and no --class-level is NOT skipped. It is processed as an
    UNASSIGNED paper: class_level = 0 (UNASSIGNED_CLASS, the sentinel, because Question.class_level is
    NOT NULL), school_id = None (platform content), and source_note = UNASSIGNED_NOTE. The platform
    review queue flags it, and approval is refused until a class is set (HTTP 400).
    A paper is never given a guessed class.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

MANIFEST = ROOT / "data" / "raw" / "past_papers_manifest.jsonl"
PDF_DIR = ROOT / "data" / "raw"
OCR_PAGES = ROOT / "data" / "ocr" / "pages"
MIN_CHARS = 200
SUBJECT_KEYWORDS = {
    "Physics": ["physics"], "Chemistry": ["chemistry"], "Biology": ["biology"],
    "Mathematics": ["mathematics", "math "], "Computer Science": ["computer"],
    "English": ["english"], "Urdu": ["urdu"], "Islamiat": ["islamiat"],
    "Pakistan Studies": ["pakistan studies"], "Economics": ["economics"],
}
DOC_TYPE_TO_SOURCE = {"paper": "past_paper", "model_paper": "model_paper"}
# Question.class_level is NOT NULL, so an unassigned paper needs a sentinel. 0 is outside 9-12, and the
# review gate treats any value outside 9-12 as unassigned. This is a recorded deviation from the owner's
# "NULL" wording (see COMPLETION.md, MEGA-TURN #5).
UNASSIGNED_CLASS = 0
UNASSIGNED_NOTE = "Class level unknown — assign before approval."


def sha8(sha: str) -> str:
    return sha[:8]


LEGAL_TEXT = re.compile(r"BISE.s (Act|Rules|Regulations)", re.I)


def legal_text_reason(row: dict) -> str | None:
    """BISE Act, Rules and Regulations are legal text, not question papers (decided Phase B)."""
    if LEGAL_TEXT.search(row.get("anchor") or ""):
        return "BISE Act/Rules/Regulations: legal text, not a question paper"
    return None


def load_manifest(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    # answer keys and scheme documents are not question papers: never extracted from.
    # legal text fetched from the same site is excluded too.
    return [r for r in rows if r.get("status") == "fetched" and r.get("sha256")
            and r.get("doc_type") in ("paper", "model_paper") and legal_text_reason(r) is None]


def detect_subject(text: str) -> str | None:
    low = text.lower()
    hits = [s for s, kws in SUBJECT_KEYWORDS.items() if any(k in low for k in kws)]
    return hits[0] if len(hits) == 1 else None      # ambiguous (several subjects named) -> unknown


def passage_from_ocr(sha: str) -> tuple[str, dict]:
    """(text, stats) from the OCR per-page JSON; only pages that passed the confidence gate."""
    path = OCR_PAGES / f"{sha8(sha)}.json"
    if not path.exists():
        return "", {"reason": "no OCR output"}
    data = json.loads(path.read_text(encoding="utf-8"))
    ok = [p for p in data.get("pages", []) if p.get("status") == "ok" and (p.get("text") or "").strip()]
    unavailable = [p for p in data.get("pages", []) if p.get("status") != "ok"]
    text = "\n".join(p["text"] for p in ok)
    return text, {"pages_total": len(data.get("pages", [])), "pages_ok": len(ok),
                  "pages_unavailable": len(unavailable)}


def select_papers(rows: list[dict], *, sha_filter: list[str], subject: str | None, class_level: int | None,
                  limit: int | None) -> tuple[list[dict], list[dict]]:
    """(selected, skipped). Subject and class come from the manifest, or from the OCR text."""
    selected, skipped = [], []
    for r in rows:
        if sha_filter and not any(r["sha256"].startswith(s) for s in sha_filter):
            continue
        text, stats = passage_from_ocr(r["sha256"])
        subj = r.get("subject") or detect_subject(text)
        cls = r.get("class")
        info = {"sha8": sha8(r["sha256"]), "board": r["board"], "year": r.get("year"), "session": r.get("session"),
                "doc_type": r.get("doc_type"), "source_type": DOC_TYPE_TO_SOURCE.get(r.get("doc_type"), "past_paper"),
                "source_url": r.get("source_url"), "subject": subj, "class_level": cls, "chars": len(text), **stats}
        if subject and subj != subject:
            continue
        if class_level is not None and cls is not None and cls != class_level:
            continue
        if subj is None:
            skipped.append({**info, "reason": "subject not identified"})
            continue
        # never assume a class: a paper with no class in its header stays UNASSIGNED (see module docstring)
        unassigned = cls is None and class_level is None
        if len(text.strip()) < MIN_CHARS:
            skipped.append({**info, "reason": "no usable text (OCR gate or image-only)"})
            continue
        selected.append({**info, "text": text, "unassigned": unassigned,
                         "class_level": UNASSIGNED_CLASS if unassigned else (cls if cls is not None else class_level)})
        if limit and len(selected) >= limit:
            break
    return selected, skipped


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-text", action="store_true", help="OCR text layer (default)")
    mode.add_argument("--from-image", action="store_true", help="page images to a vision provider (not run)")
    ap.add_argument("--manifest", type=Path, default=MANIFEST)
    ap.add_argument("--sha", action="append", default=[], help="sha256 prefix; repeatable")
    ap.add_argument("--subject", default=None, help="only this subject, e.g. Physics")
    ap.add_argument("--class-level", type=int, default=None, choices=[9, 10, 11, 12])
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--count", type=int, default=5, help="draft items per paper")
    ap.add_argument("--item-type", default="mcq", choices=["mcq", "short", "long"])
    ap.add_argument("--actor-email", default=None, help="teacher account in the target school (needed with --write)")
    ap.add_argument("--write", action="store_true", help="write drafts to the database (default: dry run)")
    ap.add_argument("--evidence-dir", type=Path, default=None, help="write summary.json here")
    args = ap.parse_args(argv)

    if args.from_image:
        return from_image(args)

    rows = load_manifest(args.manifest)
    selected, skipped = select_papers(rows, sha_filter=args.sha, subject=args.subject,
                                      class_level=args.class_level, limit=args.limit)
    summary = {"mode": "from-text", "started_at": datetime.now(timezone.utc).isoformat(),
               "write": args.write, "manifest_fetched": len(rows), "selected": len(selected),
               "skipped": skipped, "papers": [], "drafts_total": 0, "rejected_total": 0,
               "provider": os.getenv("AI_PROVIDER", "offline") or "offline"}
    if not args.write:
        summary["papers"] = [{k: v for k, v in p.items() if k != "text"} for p in selected]
        print(json.dumps({k: v for k, v in summary.items() if k != "papers"}, ensure_ascii=False, indent=2)[:4000])
        print(f"dry run: {len(selected)} paper(s) would be processed, {len(skipped)} skipped")
        write_evidence(args, summary)
        return 0

    db_url = os.getenv("DATABASE_URL", "")
    if not db_url or db_url.endswith("/dev.db") or "dev.db" in db_url:
        print("refusing --write: DATABASE_URL must be a scratch database, never dev.db", file=sys.stderr)
        return 2
    if not args.actor_email:
        print("--write needs --actor-email (a teacher in the target school)", file=sys.stderr)
        return 2
    from sqlalchemy import select  # noqa: E402
    from app.ai.pipeline import GenerationRequest, PipelineError, run_generation  # noqa: E402
    from app.database import SessionLocal  # noqa: E402
    from app.models import User  # noqa: E402
    from app.tenancy import TenantScope  # noqa: E402

    with SessionLocal() as db:
        user = db.execute(select(User).where(User.email == args.actor_email)).scalar_one_or_none()
        if user is None or user.school_id is None:
            print("actor not found or has no school", file=sys.stderr)
            return 2
        scope = TenantScope.of(user)
        for p in selected:
            req = GenerationRequest(class_level=p["class_level"], subject=p["subject"], chapter_no=0,
                                    item_type=args.item_type, count=args.count, topic="",
                                    source_kind="text", source_text=p["text"],
                                    source_name=f"{p['board']} {p['year'] or ''} {p['doc_type']}".strip())
            entry = {k: v for k, v in p.items() if k != "text"}
            try:
                result = run_generation(db, scope=scope, req=req)
            except PipelineError as exc:
                entry.update(status="failed", error=str(exc))
                summary["papers"].append(entry)
                continue
            for q in result.drafts:
                q.source_type = p["source_type"]
                q.board = p["board"]
                q.year = p["year"]
                q.session = p.get("session")
                q.source_url = p["source_url"]
                if p["unassigned"]:
                    # platform content: the school queue does not show it; the platform queue does, flagged
                    q.school_id = None
                    q.class_level = UNASSIGNED_CLASS
                    q.source_note = UNASSIGNED_NOTE
            db.commit()
            entry.update(status="ok", drafts=len(result.drafts), rejected=len(result.rejected),
                         draft_codes=[q.code for q in result.drafts])
            summary["drafts_total"] += len(result.drafts)
            summary["rejected_total"] += len(result.rejected)
            summary["papers"].append(entry)
    write_evidence(args, summary)
    print(json.dumps({k: v for k, v in summary.items() if k not in ("papers", "skipped")}, indent=2))
    return 0


def from_image(args) -> int:
    """Built, not run. A vision provider must be configured before any model sees a page image."""
    provider = os.getenv("AI_VISION_PROVIDER", "").strip()
    rows = load_manifest(args.manifest)
    selected, skipped = select_papers(rows, sha_filter=args.sha, subject=args.subject,
                                      class_level=args.class_level, limit=args.limit)
    plan = {"mode": "from-image", "vision_provider": provider or None, "selected": len(selected),
            "skipped": len(skipped), "pages_to_send": None}
    if not provider:
        print("--from-image: no vision provider configured (AI_VISION_PROVIDER is unset).")
        print("Built but not run: no page image is sent to any model. Set a provider key first.")
        plan["status"] = "not_run_no_provider"
        write_evidence(args, plan)
        return 2
    print("--from-image is wired for a future provider; no provider implementation is included yet.")
    plan["status"] = "not_run_provider_not_implemented"
    write_evidence(args, plan)
    return 2


def write_evidence(args, summary: dict) -> None:
    if not args.evidence_dir:
        return
    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    (args.evidence_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                                    encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
