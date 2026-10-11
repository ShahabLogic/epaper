"""Paper version history (Slice 7).

A revision is a snapshot of what a paper said at a moment that mattered. The snapshot holds
the editable details (title, session, school name, watermark, answer-key flag, duration)
plus the paper's structure: sections, and for each item the question it draws on, its
position and its marks.

The rules this module keeps:

* **Append-only.** Revisions are never updated or deleted. The database guard (R-48) enforces
  that; this module only ever inserts.
* **Restore appends.** Restoring an older snapshot writes a NEW revision that says where it
  came from. The history still shows every state the paper has been in.
* **Export records what left the building.** A download always takes a snapshot, because the
  snapshot is the proof of what was printed. Edits and restores snapshot only when the content
  really changed, so the history does not fill with no-ops.
* **Items are fixed after generation.** Only the editable details can be restored. A restore
  that would change the question list reports that difference and does not apply it. Changing
  which questions a printed paper carries is a separate feature (D-17).
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Paper, PaperRevision, User

#: The details a teacher may change after generation. Everything else is structure.
EDITABLE_FIELDS = (
    "title_en",
    "title_ur",
    "session_label",
    "school_name",
    "watermark_text",
    "show_answer_key",
    "duration_minutes",
)


# ---------------------------------------------------------------------------
# snapshots
# ---------------------------------------------------------------------------
def snapshot(paper: Paper) -> dict[str, Any]:
    """The paper's state as plain JSON. Pure: reads, never writes."""
    meta: dict[str, Any] = {f: getattr(paper, f) for f in EDITABLE_FIELDS}
    meta.update({
        "code": paper.code,
        "variant_code": paper.variant_code,
        "total_marks": paper.total_marks,
        "pattern_code": paper.pattern.code if paper.pattern else "",
    })
    sections = []
    for sec in sorted(paper.sections, key=lambda s: s.sort_order):
        items = []
        for it in sorted(sec.items, key=lambda i: i.sort_order):
            items.append({
                "position": it.sort_order,
                "question_id": it.question_id,
                "code": it.question.code if it.question else None,
                "marks": it.marks,
                "block_label": it.block_label,
                "block_attempt": it.block_attempt,
            })
        sections.append({
            "code": sec.code,
            "title_en": sec.title_en,
            "items_to_attempt": sec.items_to_attempt,
            "marks_per_item": sec.marks_per_item,
            "section_marks": sec.section_marks,
            "items": items,
        })
    return {"meta": meta, "sections": sections}


def content_hash(snap: dict[str, Any]) -> str:
    canonical = json.dumps(snap, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def latest(db: Session, paper_id: int) -> Optional[PaperRevision]:
    return db.execute(
        select(PaperRevision)
        .where(PaperRevision.paper_id == paper_id)
        .order_by(PaperRevision.revision_no.desc())
        .limit(1)
    ).scalars().first()


def _next_no(db: Session, paper_id: int) -> int:
    current = db.execute(
        select(func.max(PaperRevision.revision_no)).where(PaperRevision.paper_id == paper_id)
    ).scalar_one()
    return int(current or 0) + 1


def _append(db: Session, paper: Paper, action: str, *, note: Optional[str],
            actor: Optional[User], snap: dict[str, Any]) -> PaperRevision:
    row = PaperRevision(
        paper_id=paper.id,
        revision_no=_next_no(db, paper.id),
        action=action,
        note=(note or None),
        content_hash=content_hash(snap),
        snapshot=snap,
        actor_user_id=actor.id if actor else None,
        actor_email=actor.email if actor else None,
    )
    db.add(row)
    db.flush()
    return row


def ensure_baseline(db: Session, paper: Paper) -> None:
    """Papers made before history existed get one honest starting point: their state the
    first time anyone looks at them. No edit existed before this slice, so this is the
    state they were generated in."""
    if latest(db, paper.id) is None:
        _append(
            db, paper, "baseline",
            note="History starts here. This paper predates version history; this is its state now.",
            actor=None, snap=snapshot(paper),
        )


def record(db: Session, paper: Paper, action: str, *, note: Optional[str] = None,
           actor: Optional[User] = None) -> PaperRevision:
    """Snapshot unconditionally (used for create and export). A brand-new paper gets its
    first revision as `create` — it has no earlier state to baseline."""
    if action != "create":
        ensure_baseline(db, paper)
    return _append(db, paper, action, note=note, actor=actor, snap=snapshot(paper))


def record_if_changed(db: Session, paper: Paper, action: str, *, note: Optional[str] = None,
                      actor: Optional[User] = None) -> Optional[PaperRevision]:
    """Snapshot only when the content differs from the latest revision."""
    ensure_baseline(db, paper)
    snap = snapshot(paper)
    last = latest(db, paper.id)
    if last is not None and last.content_hash == content_hash(snap):
        return None
    return _append(db, paper, action, note=note, actor=actor, snap=snap)


# ---------------------------------------------------------------------------
# diff
# ---------------------------------------------------------------------------
def diff(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """What changed going from snapshot `a` to snapshot `b`."""
    meta_changes = []
    for key in sorted(set(a["meta"]) | set(b["meta"])):
        before, after = a["meta"].get(key), b["meta"].get(key)
        if before != after:
            meta_changes.append({"field": key, "from": before, "to": after,
                                 "editable": key in EDITABLE_FIELDS})

    def index(snap):
        out = {}
        for sec in snap["sections"]:
            for it in sec["items"]:
                out[it["question_id"]] = (sec["code"], it["position"], it["marks"], it["code"])
        return out

    ia, ib = index(a), index(b)
    added = [{"question_id": q, "code": ib[q][3], "section": ib[q][0]}
             for q in sorted(set(ib) - set(ia))]
    removed = [{"question_id": q, "code": ia[q][3], "section": ia[q][0]}
               for q in sorted(set(ia) - set(ib))]
    moved = [{"question_id": q, "code": ib[q][3], "from_position": ia[q][1],
              "to_position": ib[q][1]}
             for q in sorted(set(ia) & set(ib)) if ia[q][:2] != ib[q][:2]]
    sections_a = [s["code"] for s in a["sections"]]
    sections_b = [s["code"] for s in b["sections"]]

    return {
        "identical": not meta_changes and not added and not removed and not moved
                     and sections_a == sections_b,
        "meta_changes": meta_changes,
        "items_added": added,
        "items_removed": removed,
        "items_moved": moved,
        "sections_from": sections_a,
        "sections_to": sections_b,
        "structure_changed": bool(added or removed or moved or sections_a != sections_b),
    }


# ---------------------------------------------------------------------------
# edit and restore
# ---------------------------------------------------------------------------
def apply_editable(paper: Paper, changes: dict[str, Any]) -> list[str]:
    """Set editable fields that actually changed. Returns the names that changed."""
    changed = []
    for key, value in changes.items():
        if key not in EDITABLE_FIELDS:
            continue
        if getattr(paper, key) != value:
            setattr(paper, key, value)
            changed.append(key)
    return changed


def restore(db: Session, paper: Paper, target: PaperRevision, actor: User) -> dict[str, Any]:
    """Re-apply the editable details of `target`. Structure is never touched.

    Returns what was applied and what was reported but not applied. Always appends a
    revision when something changed, so the restore itself is in the history.
    """
    ensure_baseline(db, paper)
    snap = target.snapshot
    wanted = {k: snap["meta"].get(k) for k in EDITABLE_FIELDS if k in snap["meta"]}
    applied = apply_editable(paper, wanted)

    current = snapshot(paper)
    structural = diff(current, snap)
    not_applied = {
        "structure_changed": structural["structure_changed"],
        "items_added": structural["items_added"],
        "items_removed": structural["items_removed"],
        "items_moved": structural["items_moved"],
    }

    new_rev = None
    if applied:
        db.flush()
        new_rev = _append(
            db, paper, "restore",
            note=f"Editable details restored from v{target.revision_no}: {', '.join(applied)}",
            actor=actor, snap=snapshot(paper),
        )
    return {"applied_fields": applied, "not_applied": not_applied, "revision": new_rev}


def edit(db: Session, paper: Paper, changes: dict[str, Any], actor: User) -> dict[str, Any]:
    ensure_baseline(db, paper)
    applied = apply_editable(paper, changes)
    if not applied:
        return {"applied_fields": [], "revision": None}
    db.flush()
    rev = _append(db, paper, "edit", note=f"Edited: {', '.join(applied)}",
                  actor=actor, snap=snapshot(paper))
    return {"applied_fields": applied, "revision": rev}


def current_revision_no(db: Session, paper: Paper) -> Optional[int]:
    """The NEWEST revision whose content matches the paper as it stands. Two revisions can
    share one state (an export of an unedited paper); only the newer one is 'current'."""
    now = content_hash(snapshot(paper))
    row = db.execute(
        select(PaperRevision.revision_no)
        .where(PaperRevision.paper_id == paper.id, PaperRevision.content_hash == now)
        .order_by(PaperRevision.revision_no.desc())
        .limit(1)
    ).scalars().first()
    return int(row) if row is not None else None


def get_revision(db: Session, paper: Paper, revision_no: int) -> PaperRevision:
    row = db.execute(
        select(PaperRevision).where(
            PaperRevision.paper_id == paper.id, PaperRevision.revision_no == revision_no
        )
    ).scalars().first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Revision v{revision_no} does not exist")
    return row
