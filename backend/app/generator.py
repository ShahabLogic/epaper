"""Paper generator — basket-aware.

Real BISE papers are not three flat buckets. They are sub-questions (Q.2, Q.3, Q.4)
each drawn from a fixed set of chapters with its own attempt rule ("any FIVE of
eight"). This module honours that.

Every draw goes through QuestionRepository.candidates(), i.e. through the visibility
gate, so a quarantined question can never land on a paper while Tier B is OFF.

Randomisation is seeded and the seed is persisted on the paper, so a paper is
reproducible (needed later for A–Z anti-cheating variants).
"""
from __future__ import annotations

import random
import secrets
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.cognitive import (
    MatchPolicy,
    build_report,
    load_tags,
    match_section,
    not_applied,
)
from app.models import (
    VARIANT_LETTERS,
    Paper,
    PaperQuestion,
    PaperSection,
    TierBUsage,
)
from app.tenancy import TenantScope
from app.repository import QuestionRepository


class GeneratorError(RuntimeError):
    """Raised when the visible bank cannot satisfy the pattern."""


def _split_unseen(pool: list, exclude_ids: frozenset | set) -> tuple[list, list]:
    """Split a pool into (questions no sibling used, questions a sibling used)."""
    if not exclude_ids:
        return list(pool), []
    unseen = [q for q in pool if q.id not in exclude_ids]
    seen = [q for q in pool if q.id in exclude_ids]
    return unseen, seen


def _draw_with_quotas(rng, pool_by_chapter: dict[int, list], quotas: dict[int, int],
                      section_label: str, exclude_ids: frozenset | set = frozenset()) -> list:
    """Draw `quotas[ch]` questions from each chapter, failing loudly if short.

    Variants: the unseen part of each chapter pool is drawn from first; items a sibling
    already used enter the draw only to cover a quota the unseen part cannot fill.
    """
    chosen, shortages = [], []
    for ch, want in sorted(quotas.items()):
        pool = pool_by_chapter.get(ch, [])
        if len(pool) < want:
            shortages.append(
                f"{section_label}: need {want} from chapter {ch}, only {len(pool)} in the visible bank"
            )
            continue
        unseen, seen = _split_unseen(pool, exclude_ids)
        picked = rng.sample(unseen, min(want, len(unseen)))
        if len(picked) < want:
            picked += rng.sample(seen, want - len(picked))
        chosen.extend(picked)
    if shortages:
        raise GeneratorError("Insufficient questions to satisfy the pattern. " + " | ".join(shortages))
    return chosen


def _pool_by_chapter(questions) -> dict[int, list]:
    out: dict[int, list] = {}
    for q in questions:
        out.setdefault(q.chapter_no, []).append(q)
    return out


def _build_blocks(scope: TenantScope, db, pattern, section, rng,
                  exclude_ids: frozenset | set = frozenset(),
                  chapter_filter: list[int] | None = None) -> list[dict]:
    """Return the printable blocks of one pattern section.

    `exclude_ids` carries the questions this paper's sibling variants already used; the
    draw prefers everything else (Slice 5).
    """
    # ---- no baskets: one flat block -------------------------------------------
    if not section.baskets:
        pool = QuestionRepository.candidates(
            scope, db, class_level=pattern.class_level, subject=pattern.subject,
            item_type=section.item_type,
            # A teacher-supplied restriction applies to every section, baskets included.
            chapters=chapter_filter or None,
        )
        quotas = None
        # The board's MCQ chapter quotas describe a *whole-book* paper. A teacher who
        # restricts the paper to chosen chapters is not asking for the board's spread
        # across nine chapters they excluded, so the quotas are dropped within the
        # filter (the section still gets its full `items_to_set`).
        if section.item_type == "mcq" and pattern.mcq_chapter_quotas and not chapter_filter:
            quotas = {int(k): int(v) for k, v in pattern.mcq_chapter_quotas.items()}
            chosen = _draw_with_quotas(rng, _pool_by_chapter(pool), quotas,
                                       f"Section {section.code}", exclude_ids)
        else:
            if len(pool) < section.items_to_set:
                raise GeneratorError(
                    f"Section {section.code}: need {section.items_to_set} '{section.item_type}' "
                    f"items, only {len(pool)} available in the visible bank"
                )
            # flat (non-chapter-quota) section: unseen first, then the rest
            unseen_ids = [q for q in pool if q.id not in exclude_ids]
            rest_ids = [q for q in pool if q.id in exclude_ids]
            chosen = rng.sample(unseen_ids, min(section.items_to_set, len(unseen_ids)))
            if len(chosen) < section.items_to_set:
                chosen += rng.sample(rest_ids, section.items_to_set - len(chosen))
        chosen.sort(key=lambda q: (q.chapter_no, q.code))
        return [{
            "label": section.code,
            "items": chosen,
            "items_to_attempt": section.items_to_attempt,
            "marks_per_item": section.marks_per_item,
            "numbering": "numeric",
            "instruction": section.instruction_en,
        }]

    # ---- baskets: one printed sub-question each --------------------------------
    blocks: list[dict] = []
    used_ids: set[int] = set()
    for basket in sorted(section.baskets, key=lambda b: b.sort_order):
        chapters = [int(c) for c in (basket.chapter_ids or [])]
        if basket.chapter_quotas:
            chapters = chapters or [int(c) for c in basket.chapter_quotas.keys()]
        if chapter_filter:
            # Narrow, never redirect: a basket that asks for chapters 4–6 must not be
            # filled from chapters 1–3 just because the filter named them. If nothing
            # survives the intersection the draw fails loudly below, which is the
            # honest outcome — "Q.3 of a board paper is from chapters 4–6".
            chapters = [c for c in chapters if c in chapter_filter]
        pool = QuestionRepository.candidates(
            scope, db, class_level=pattern.class_level, subject=pattern.subject,
            item_type=section.item_type, chapters=chapters,
        )
        # never repeat across baskets of THIS paper; sibling variants are a preference
        pool_this_paper = [q for q in pool if q.id not in used_ids]
        effective_exclude = set(exclude_ids) | used_ids

        if basket.chapter_quotas:
            quotas = {int(k): int(v) for k, v in basket.chapter_quotas.items()}
            if chapter_filter:
                # A chapter the teacher excluded from a chapter-grouped basket does not
                # silently disappear: its demand moves to the chapters that survived, so
                # the printed sub-question still offers its full "attempt any five of
                # eight". If those chapters cannot carry it, the draw fails loudly.
                dropped = sum(v for k, v in quotas.items() if k not in chapter_filter)
                quotas = {k: v for k, v in quotas.items() if k in chapter_filter}
                keys = sorted(quotas)
                for i in range(dropped):
                    if not keys:
                        break
                    quotas[keys[i % len(keys)]] += 1
            chosen = _draw_with_quotas(rng, _pool_by_chapter(pool_this_paper), quotas,
                                       basket.label, effective_exclude)
        else:
            want = basket.items_to_set or section.items_to_set
            if len(pool_this_paper) < want:
                raise GeneratorError(
                    f"{basket.label}: need {want} '{section.item_type}' items from chapters "
                    f"{chapters}, only {len(pool_this_paper)} available in the visible bank"
                )
            unseen_ids = [q for q in pool_this_paper if q.id not in effective_exclude]
            rest_ids = [q for q in pool_this_paper if q.id in effective_exclude]
            chosen = rng.sample(unseen_ids, min(want, len(unseen_ids)))
            if len(chosen) < want:
                chosen += rng.sample(rest_ids, want - len(chosen))

        used_ids.update(q.id for q in chosen)
        chosen.sort(key=lambda q: (q.chapter_no, q.code))
        blocks.append({
            "label": basket.label,
            "items": chosen,
            "items_to_attempt": basket.items_to_attempt or len(chosen),
            "marks_per_item": section.marks_per_item,
            "numbering": "question" if section.item_type == "long" else "roman",
            "instruction": None,
        })
    return blocks


def generate_paper(
    db: Session,
    *,
    scope: TenantScope,
    teacher_id: int,
    pattern,
    school_name: str,
    session_label: str,
    watermark_text: str | None,
    show_answer_key: bool,
    seed: int | None = None,
    chapters: list[int] | None = None,
    # --- Slice 5: variants -----------------------------------------------------
    variant_code: str | None = None,
    base_paper_id: int | None = None,
    exclude_ids: frozenset | set | None = None,
    # --- Package B: cognitive (K/U/A) matching. None = off. ---------------------
    cognitive_mode: str | None = None,
) -> Paper:
    """Draw one paper. `exclude_ids` holds questions a sibling variant already used;
    the draw prefers everything else, so a family of variants is as disjoint as the
    visible bank allows."""
    if seed is None:
        seed = secrets.randbelow(10**9)
    rng = random.Random(seed)
    exclude_ids = frozenset(exclude_ids or ())
    chapter_filter = sorted({int(c) for c in chapters}) if chapters else None

    paper = Paper(
        code=f"P-{secrets.token_hex(3).upper()}",
        school_id=scope.school_id,
        created_by=teacher_id,
        pattern_id=pattern.id,
        title_en=f"{pattern.subject} — Class {pattern.class_level}",
        class_level=pattern.class_level,
        subject=pattern.subject,
        session_label=session_label,
        duration_minutes=pattern.duration_minutes,
        total_marks=pattern.total_marks,
        school_name=school_name,
        watermark_text=watermark_text or school_name,
        show_answer_key=show_answer_key,
        shuffle_seed=seed,
        variant_code=variant_code,
        base_paper_id=base_paper_id,
        chapter_filter=",".join(str(c) for c in chapter_filter) if chapter_filter else None,
        # snapshot: what the school's Tier B state was when this paper was made
        tier_b_enabled=bool(scope.allows_tier_b),
        contains_tier_b=False,
    )

    # ---- validate everything BEFORE writing anything ----
    plan: list[tuple] = []
    for sec in sorted(pattern.sections, key=lambda s: s.sort_order):
        plan.append((sec, _build_blocks(scope, db, pattern, sec, rng, exclude_ids,
                                        chapter_filter)))

    # ---- Package B: bring each TOS-specified section toward its K/U/A split ----
    # (the report is attached to the paper once the paper exists, below)
    cognitive_report = None
    if cognitive_mode is not None:
        policy = MatchPolicy(mode=cognitive_mode)
        spec_by_section = ((pattern.cognitive_spec or {}).get("sections") or {})
        if chapter_filter:
            # The TOS split describes a whole-book paper; a chapter restriction is not
            # asked to meet it (same rule as the chapter quotas). Said out loud.
            cognitive_report = not_applied(
                "Cognitive quotas not applied: this paper is restricted to chapters "
                + ", ".join(str(c) for c in chapter_filter) + ".", policy)
        elif not spec_by_section:
            cognitive_report = not_applied(
                "This pattern has no published cognitive spec.", policy)
        else:
            section_reports = []
            for sec, blocks in plan:
                spec = spec_by_section.get(sec.code)
                if not spec:
                    continue
                pool = QuestionRepository.candidates(
                    scope, db, class_level=pattern.class_level, subject=pattern.subject,
                    item_type=sec.item_type,
                )
                tags = load_tags(db, [q.id for q in pool], school_id=scope.school_id)
                section_reports.append(match_section(
                    blocks, section_code=sec.code, spec=spec, pool=pool, tags=tags,
                    policy=policy, rng=rng,
                ))
            cognitive_report = build_report(section_reports, policy)

    for i, (sec, blocks) in enumerate(plan):
        psec = PaperSection(
            code=sec.code,
            title_en=sec.title_en,
            instruction_en=sec.instruction_en,
            items_to_attempt=sec.items_to_attempt,
            marks_per_item=sec.marks_per_item,
            section_marks=sec.section_marks,
            sort_order=i,
        )
        order = 0
        for b_idx, block in enumerate(blocks):
            for q in block["items"]:
                psec.items.append(
                    PaperQuestion(
                        question_id=q.id,
                        sort_order=order,
                        marks=block["marks_per_item"],
                        block_label=block["label"] if len(blocks) > 1 else None,
                        block_sort=b_idx,
                        block_attempt=block["items_to_attempt"],
                    )
                )
                order += 1
                q.usage_count = (q.usage_count or 0) + 1
                q.last_used_at = datetime.now(timezone.utc)
        paper.sections.append(psec)

    # ---- mark Tier B usage -------------------------------------------------
    # The paper records whether it drew on quarantined third-party content, and
    # every individual use is written to `tier_b_usage` (spec: internal marker).
    # NB: taken from the selection plan, not from `paper.sections` — relationship
    # attributes on still-pending objects are not loadable, so `item.question`
    # would silently be None and the marker would be lost.
    tier_b_ids = [
        q.id
        for _sec, blocks in plan
        for block in blocks
        for q in block["items"]
        if q.tier == "B"
    ]
    paper.contains_tier_b = bool(tier_b_ids)

    paper.cognitive_report = cognitive_report

    # flush first so `paper.id` exists when the usage rows reference it
    db.add(paper)
    db.flush()

    if tier_b_ids:
        for qid in dict.fromkeys(tier_b_ids):
            db.add(
                TierBUsage(
                    school_id=scope.school_id,
                    user_id=teacher_id,
                    question_id=qid,
                    paper_id=paper.id,
                )
            )

    db.commit()
    db.refresh(paper)
    return paper


# ---------------------------------------------------------------------------
# Slice 5 — A–Z anti-cheating variants
# ---------------------------------------------------------------------------

class VariantError(RuntimeError):
    """Raised when a variant request cannot be honoured (e.g. Z is already taken)."""


def _question_ids(paper: Paper) -> set[int]:
    return {item.question_id for sec in paper.sections for item in sec.items}


def generate_variants(
    db: Session,
    *,
    scope: TenantScope,
    teacher_id: int,
    base: Paper,
    count: int,
) -> tuple[Paper, list[Paper]]:
    """Draw `count` sibling variants of `base` and return (family_root, new_papers).

    The base paper is variant "A" (a paper made before Slice 5 is promoted to "A" the
    first time it gains a sibling). Each new variant re-draws from the same pattern,
    session and chapter filter, preferring questions no earlier member of the family
    used, so a class split across rows does not all sit the same paper.
    """
    if count < 1:
        raise VariantError("A variant count of at least 1 is required.")
    if count > len(VARIANT_LETTERS):
        raise VariantError(
            f"The A–Z scheme allows {len(VARIANT_LETTERS)} variants; {count} were requested."
        )

    family_root = base
    if base.base_paper_id:
        family_root = db.execute(
            select(Paper).where(Paper.id == base.base_paper_id, Paper.school_id == scope.school_id)
        ).scalars().first() or base

    # every paper already in this family, root first
    root_id = family_root.id
    members = list(db.execute(
        select(Paper).where(
            Paper.school_id == scope.school_id,
            or_(Paper.id == root_id, Paper.base_paper_id == root_id),
        ).order_by(Paper.variant_code)
    ).scalars().all())

    # the root is "A"; promote it on first use so the family is never letterless
    if not family_root.variant_code:
        family_root.variant_code = VARIANT_LETTERS[0]
    if family_root.base_paper_id is not None:      # a root never points at a sibling
        family_root.base_paper_id = None
    db.flush()

    taken = {m.variant_code for m in members if m.variant_code}
    free = [letter for letter in VARIANT_LETTERS if letter not in taken]
    if len(free) < count:
        raise VariantError(
            f"This paper already has {len(taken)} variant(s); only {len(free)} of the "
            f"{len(VARIANT_LETTERS)} letters A–Z remain."
        )

    used_ids = set()
    for m in members:
        used_ids |= _question_ids(m)

    chapter_filter = (
        [int(c) for c in family_root.chapter_filter.split(",") if c.strip()]
        if family_root.chapter_filter else None
    )

    created: list[Paper] = []
    for letter in free[:count]:
        variant = generate_paper(
            db,
            scope=scope,
            teacher_id=teacher_id,
            pattern=family_root.pattern,
            school_name=family_root.school_name,
            session_label=family_root.session_label,
            watermark_text=family_root.watermark_text,
            show_answer_key=family_root.show_answer_key,
            chapters=chapter_filter,
            variant_code=letter,
            base_paper_id=root_id,
            exclude_ids=used_ids,
            # a sibling is matched the same way as its family, so variants stay comparable
            cognitive_mode=(family_root.cognitive_report or {}).get("mode")
            if (family_root.cognitive_report or {}).get("applied") else None,
        )
        created.append(variant)
        used_ids |= _question_ids(variant)

    # family listing needs the fresh rows loaded with their sections
    return family_root, created
