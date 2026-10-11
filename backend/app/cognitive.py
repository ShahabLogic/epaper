"""Cognitive (K/U/A) matching for the paper generator — Package B.

The board's Table of Specifications splits each section's items by cognitive level
(Knowledge / Understanding / Application). For the SLO pattern that split is published
(`BoardPattern.cognitive_spec`), and when a teacher turns matching on, the generator
tries to deliver it.

Two layers of provenance are kept apart throughout (owner's rule):
  * the QUESTION's provenance (source_type, tier) — untouched here;
  * the TAG's provenance (`question_slos.slo_source`): board | authored | inferred.

Modes:
  * strict    — only board and authored tags count as a match.
  * inclusive — board, authored and inferred tags count (the default).
Under strict a section may fall short; the report says so instead of quietly filling it.

Algorithm (per section, after the chapter-quota draw has already run):
  1. Keep every chosen item whose tag satisfies a remaining K/U/A need.
  2. For each remaining need, swap in an unused pool question of that level from the
     SAME chapter in place of an unsatisfied item. Chapter quotas and basket membership
     are therefore never disturbed — only which question fills a slot changes.
  3. Whatever cannot be matched stays as drawn: a fallback to any level in the chapter
     pool. It is counted, named, and reported as a shortfall — never silent.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

LEVELS = ("K", "U", "A")
LEVEL_NAME = {"K": "knowledge", "U": "understanding", "A": "application"}
NAME_TO_CODE = {v: k for k, v in LEVEL_NAME.items()}
MODE_SOURCES = {
    # school_certified counts under strict too: a SchoolAdmin certified it for this school,
    # the same standing as an authored tag. Only the unreviewed inference is excluded.
    "strict": ("board", "authored", "school_certified"),
    "inclusive": ("board", "authored", "school_certified", "inferred"),
}
SOURCES = ("board", "authored", "school_certified", "inferred")

TOS_LABEL = "BISE Attock TOS (TOS_physics_9.pdf, Dec 2022)"

#: One tag, as the matcher sees it: (SLO code, K|U|A, tag provenance).
Tag = tuple[str, str, str]


@dataclass(frozen=True)
class MatchPolicy:
    mode: str = "inclusive"

    def __post_init__(self):
        if self.mode not in MODE_SOURCES:
            raise ValueError(f"unknown cognitive mode {self.mode!r}")

    @property
    def sources(self) -> tuple[str, ...]:
        return MODE_SOURCES[self.mode]


def question_level(tags: Iterable[Tag], policy: MatchPolicy) -> tuple[str | None, str | None]:
    """(K|U|A, source) from the tags a policy allows. Lowest SLO code wins, so the answer
    is deterministic when a question carries more than one tag."""
    allowed = [t for t in sorted(tags) if t[2] in policy.sources]
    if not allowed:
        return None, None
    _code, level, source = allowed[0]
    return level, source


def load_tags(db, question_ids: Iterable[int], school_id: int | None = None) -> dict[int, list[Tag]]:
    """Every tag on the given questions, with its provenance, as one school sees it.

    With `school_id`, an INFERRED tag that this school certified reads as `school_certified`.
    Without it, the base provenance is returned. Certification never changes another school's
    view, and it never changes the stored tag.
    """
    from sqlalchemy import select

    from app.models import SLO, question_slos
    from app.slo_certification import active_keys, effective_source

    ids = list(question_ids)
    out: dict[int, list[Tag]] = {qid: [] for qid in ids}
    if not ids:
        return out
    rows = db.execute(
        select(question_slos.c.question_id, question_slos.c.slo_id, SLO.code,
               SLO.cognitive_level, question_slos.c.slo_source)
        .join(SLO, SLO.id == question_slos.c.slo_id)
        .where(question_slos.c.question_id.in_(ids))
    ).all()
    certified = active_keys(db, school_id, ids) if school_id is not None else set()
    for qid, slo_id, code, level_name, source in rows:
        eff = effective_source(source, (qid, slo_id) in certified)
        out.setdefault(qid, []).append((code, NAME_TO_CODE.get(level_name, "U"), eff))
    return out


def empty_counts() -> dict[str, int]:
    return {"K": 0, "U": 0, "A": 0}


def _max_flow(chapters: dict[int, int], avail: dict[tuple[int, str], int],
              need: dict[str, int]) -> dict[tuple[int, str], int]:
    """Largest assignment of slots to levels, per chapter, under global level caps.

    Network: source -> chapter (capacity = slots in that chapter, fixed by the board's
    chapter quota) -> level (capacity = questions of that level available in that chapter)
    -> sink (capacity = the section's K/U/A need). Edmonds–Karp on a graph this small is
    instant, and it is the difference between a greedy that misses a feasible match and
    one that does not.
    """
    nodes = ["S"] + [("ch", c) for c in sorted(chapters)] + [("L", L) for L in LEVELS] + ["T"]
    idx = {n: i for i, n in enumerate(nodes)}
    n = len(nodes)
    cap = [[0] * n for _ in range(n)]
    for c, slots in chapters.items():
        cap[idx["S"]][idx[("ch", c)]] = slots
        for L in LEVELS:
            a = avail.get((c, L), 0)
            if a:
                cap[idx[("ch", c)]][idx[("L", L)]] = min(a, slots)
    for L in LEVELS:
        cap[idx[("L", L)]][idx["T"]] = int(need.get(L, 0))
    orig = [row[:] for row in cap]
    while True:
        parent = [-1] * n
        parent[idx["S"]] = idx["S"]
        queue = [idx["S"]]
        for u in queue:
            for v in range(n):
                if parent[v] == -1 and cap[u][v] > 0:
                    parent[v] = u
                    queue.append(v)
        if parent[idx["T"]] == -1:
            break
        bottleneck, v = float("inf"), idx["T"]
        while v != idx["S"]:
            u = parent[v]
            bottleneck = min(bottleneck, cap[u][v])
            v = u
        v = idx["T"]
        while v != idx["S"]:
            u = parent[v]
            cap[u][v] -= bottleneck
            cap[v][u] += bottleneck
            v = u
    flow: dict[tuple[int, str], int] = {}
    for c in chapters:
        for L in LEVELS:
            i, j = idx[("ch", c)], idx[("L", L)]
            f = orig[i][j] - cap[i][j]
            if f > 0 and orig[i][j] > 0:
                flow[(c, L)] = f
    return flow


def match_section(
    blocks: list[dict],
    *,
    section_code: str,
    spec: dict[str, int],
    pool: list,
    tags: dict[int, list[Tag]],
    policy: MatchPolicy,
    rng,
    level_of=None,
) -> dict:
    """Bring one drawn section toward its K/U/A spec. Mutates `blocks` in place.

    Chapter quotas are the board's and are never touched: every replacement is from the
    same chapter. What changes is which question fills a slot. `pool` is every question
    this section could draw (same class, subject, type and visibility), so a swap can only
    pick something the teacher may print.
    """
    level_of = level_of or (lambda q: question_level(tags.get(q.id, []), policy))
    requested = {L: int(spec.get(L, 0)) for L in LEVELS}

    if len(blocks) != 1:
        # Multi-part sections (baskets) draw one chapter pool per printed sub-question, so a
        # swap would have to respect each sub-question's chapter counts separately. Not
        # built yet, and the pattern that carries a spec today is flat. Said, not faked.
        return {"code": section_code, "requested": requested, "skipped": True,
                "delivered": empty_counts(), "matched": 0,
                "total": sum(len(b["items"]) for b in blocks), "fell_back": 0, "swaps": 0,
                "sources": {s: 0 for s in SOURCES}, "fallback_codes": [],
                "line": f"Section {section_code}: cognitive matching not applied "
                        "(multi-part sections are not matched yet)",
                "summary": ""}

    block = blocks[0]
    current = list(block["items"])
    current_ids = {q.id for q in current}
    by_ch: dict[int, list] = {}
    for q in current:
        by_ch.setdefault(q.chapter_no, []).append(q)

    free = [c for c in pool if c.id not in current_ids and c.chapter_no in by_ch]
    free_by_cl: dict[tuple[int, str], list] = {}
    for c in free:
        lvl = level_of(c)[0]
        if lvl:
            free_by_cl.setdefault((c.chapter_no, lvl), []).append(c)
    for lst in free_by_cl.values():
        rng.shuffle(lst)

    avail: dict[tuple[int, str], int] = {}
    for q in current:
        lvl = level_of(q)[0]
        if lvl:
            avail[(q.chapter_no, lvl)] = avail.get((q.chapter_no, lvl), 0) + 1
    for (ch, lvl), lst in free_by_cl.items():
        avail[(ch, lvl)] = avail.get((ch, lvl), 0) + len(lst)

    chapters = {ch: len(qs) for ch, qs in by_ch.items()}
    flow = _max_flow(chapters, avail, requested)

    final: list = []
    swaps = 0
    for ch in sorted(by_ch):
        cur = sorted(by_ch[ch], key=lambda q: q.id)
        chosen: list = []
        for L in LEVELS:
            want = flow.get((ch, L), 0)
            if not want:
                continue
            from_cur = [q for q in cur if q not in chosen and level_of(q)[0] == L][:want]
            chosen.extend(from_cur)
            want -= len(from_cur)
            if want:
                from_pool = free_by_cl.get((ch, L), [])[:want]
                chosen.extend(from_pool)
                swaps += len(from_pool)
                want -= len(from_pool)
            assert want == 0, "flow promised more questions than the chapter holds"
        leftovers = [q for q in cur if q not in chosen]
        new_count = len(chosen) - (len(cur) - len(leftovers))
        # the first `new_count` unmatched current questions make room for the new ones
        final.extend(chosen + leftovers[new_count:])

    # Recount against the requested budget, so delivered can never exceed what was asked.
    delivered = empty_counts()
    sources = {s: 0 for s in SOURCES}
    fallback_codes = []
    matched_ids = set()
    for q in sorted(final, key=lambda q: (q.chapter_no, q.code)):
        lvl, source = level_of(q)
        if lvl and delivered[lvl] < requested[lvl]:
            delivered[lvl] += 1
            sources[source] += 1
            matched_ids.add(q.id)
        else:
            fallback_codes.append(q.code)
    fell_back = len(final) - len(matched_ids)
    block["items"] = sorted(final, key=lambda q: (q.chapter_no, q.code))
    matched = len(matched_ids)
    return {
        "code": section_code,
        "requested": requested,
        "delivered": delivered,
        "matched": matched,
        "total": len(final),
        "fell_back": fell_back,
        "swaps": swaps,
        "sources": sources,
        "fallback_codes": fallback_codes,
        "line": _section_line(section_code, requested, delivered, fell_back),
        "summary": _summary_line(section_code, matched, len(final), sources),
    }


def _section_line(code: str, requested: dict, delivered: dict, fell_back: int) -> str:
    req = "/".join(f"{L}={requested[L]}" for L in LEVELS)
    got = "/".join(f"{L}={delivered[L]}" for L in LEVELS)
    if fell_back == 0 and all(requested[L] == delivered[L] for L in LEVELS):
        return f"Section {code}: requested {req}, delivered {got} — OK"
    tail = f", {fell_back} item{'s' if fell_back != 1 else ''} fell back to any-level" if fell_back else ""
    return f"Section {code}: requested {req}, delivered {got}{tail}"


def _summary_line(code: str, matched: int, total: int, sources: dict) -> str:
    return (f"Section {code}: {matched} of {total} matched. Sources: "
            f"{sources['board']} board, {sources['authored']} authored, "
            f"{sources.get('school_certified', 0)} school-certified, {sources['inferred']} inferred.")


def build_report(sections: list[dict], policy: MatchPolicy) -> dict:
    """The paper-level report stored on `Paper.cognitive_report`."""
    classified = sum(s["matched"] for s in sections)
    inferred = sum(s["sources"]["inferred"] for s in sections)
    # .get: reports stored before Slice 8 have no school_certified key; they count as zero.
    certified = sum(s["sources"].get("school_certified", 0) for s in sections)
    warnings = [s["line"] for s in sections if s.get("skipped") or s["fell_back"]]
    return {
        "applied": True,
        "tos": TOS_LABEL,
        "mode": policy.mode,
        "sections": sections,
        "classified": classified,
        "inferred": inferred,
        "certified": certified,
        "warnings": warnings,
    }


def not_applied(reason: str, policy: MatchPolicy) -> dict:
    return {"applied": False, "tos": TOS_LABEL, "mode": policy.mode, "reason": reason,
            "sections": [], "classified": 0, "inferred": 0, "warnings": [reason]}


#: Graduated About-This-Paper disclosure (owner decision, Package B item 4).
CAVEAT_LEAD = ("Every cognitive tag on this paper is our inference, not the board's "
               "certification.")
SECTION_NOTE = "This section's cognitive split is our inference, not the board's certification."


def disclosure(report: dict | None) -> dict:
    """What to print about cognitive matching, derived only from the stored report.

    * 0% inferred   -> the base line, nothing about inference
    * 1–50%         -> a quiet line
    * 51–99%        -> "N of M items ... inferred ..."
    * 100%          -> the caveat LEADS the About section, the N-of-M line follows, and
                       every section that carries inferred tags gets an inline note
    """
    if not report or not report.get("applied"):
        return {"lead": None, "lines": [], "section_notes": {}, "all_inferred": False}

    lines = ["Cognitive quotas per BISE TOS; see report for any shortfall."]
    m = int(report.get("classified", 0))
    n = int(report.get("inferred", 0))
    # Certified tags are NOT inferred: the school's administrator vouched for them. They are
    # counted alongside board and authored, never in the inferred count.
    totals = {k: 0 for k in SOURCES}
    for sec in report.get("sections", []):
        for k in SOURCES:
            totals[k] += int(sec.get("sources", {}).get(k, 0))
    if m and totals["school_certified"]:
        lines.append(f"Cognitive tags on this paper: {totals['board']} board, "
                     f"{totals['authored']} authored, {totals['school_certified']} certified by "
                     f"this school's administrator, {n} inferred.")
    all_inferred = m > 0 and n == m
    lead = CAVEAT_LEAD if all_inferred else None

    if n > 0:
        pct = 100.0 * n / m if m else 0.0
        if pct <= 50:
            lines.append("Some items carry inferred cognitive tags — see report.")
        else:
            lines.append(f"{n} of {m} items classified using inferred tags; the source "
                         "does not certify their level.")

    notes: dict[str, str] = {}
    for s in report.get("sections", []):
        sec_inferred = s["sources"]["inferred"]
        if sec_inferred == 0:
            continue
        if all_inferred or sec_inferred == s["matched"]:
            notes[s["code"]] = SECTION_NOTE
    return {"lead": lead, "lines": lines, "section_notes": notes,
            "all_inferred": all_inferred}
