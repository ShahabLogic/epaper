"""Structural validation and the judge — the two gates an item must pass to be kept.

These are separate gates on purpose, and they ask different questions:

**Validation** (deterministic, no model): *is this a well-formed question at all?*
Four options, exactly one marked correct, no empty strings, no repeated distractors,
an answer that exists. This catches parse damage and malformed model output. It never
needs a model and must never be skippable.

**The judge** (a *different* provider instance): *is this question any good?*
Grounded in the passage, self-contained, answerable, and not a trick. This is the
`generate -> judge with a different model` step of the pipeline, and it is the step
that stops the bank filling with fluent nonsense.

A third gate lives in the pipeline itself — **dedupe** — which asks *do we already
have this?*

An item is kept only if all three pass. Even then it lands as a **draft**, invisible to
the bank and excluded from paper generation until a human approves it. There is no
configuration that turns that off, because the alternative is an unreviewed model
output on a real exam paper.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.ai.base import extract_json_object, tokenize
from app.ai.grounding import grounding_ratio
from app.config import AI_DEDUPE_THRESHOLD


def class_label(class_level: int | None) -> str:
    """The class phrase used in prompts. 0 (or None) is the unassigned sentinel, never "Class 0"."""
    if class_level in (9, 10, 11, 12):
        return f"Class {class_level}"
    return "an unspecified class"

MAX_STEM_CHARS = 600
MAX_OPTION_CHARS = 200
MIN_GROUNDING = 0.34


@dataclass
class DraftItem:
    """One generated item, carrying everything the review screen needs to show."""

    item_type: str
    stem_en: str
    answer_en: str
    options: list[dict] = field(default_factory=list)
    bloom_level: int = 2
    difficulty: str = "medium"
    grounding_quote: str = ""

    # filled in by the gates
    verdict: str = "pending"          # pass | weak | fail
    reject_reasons: list[str] = field(default_factory=list)
    similarity: float = 0.0
    nearest_code: str | None = None
    judge_notes: str = ""

    @property
    def kept(self) -> bool:
        return self.verdict == "pass"

    def reject(self, reason: str) -> None:
        """Record a failure. A rejected item is never silently dropped — the reason
        travels with it so the teacher can see *why* the bank grew by less than
        they asked for."""
        self.verdict = "fail"
        if reason not in self.reject_reasons:
            self.reject_reasons.append(reason)


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def parse_items(raw: str) -> list[DraftItem]:
    """Turn a provider's reply into candidate items.

    Unparseable output yields **no** items, never partial ones invented by the parser.
    The integrity of this slice rests on that: a parser that fills in missing fields is
    laundering model output as validated content.
    """
    data = extract_json_object(raw)
    if data is None:
        return []
    rows = data.get("items") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return []

    out: list[DraftItem] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        item_type = str(row.get("item_type", "")).strip().lower()
        if item_type not in {"mcq", "short", "long"}:
            continue
        stem = str(row.get("stem_en", "") or "").strip()
        answer = str(row.get("answer_en", "") or "").strip()
        if not stem:
            continue
        out.append(
            DraftItem(
                item_type=item_type,
                stem_en=stem[:MAX_STEM_CHARS],
                answer_en=answer,
                options=_clean_options(row.get("options")),
                bloom_level=_clamp_int(row.get("bloom_level"), 1, 6, default=2),
                difficulty=str(row.get("difficulty", "medium") or "medium").lower(),
                grounding_quote=str(row.get("grounding_quote", "") or "")[:MAX_STEM_CHARS],
            )
        )
    return out


def _clean_options(raw: object) -> list[dict]:
    """Normalise options to `A/B/C/D` + text + is_correct, dropping junk.

    Also repairs the commonest model error — marking more than one option correct — by
    keeping the first and clearing the rest. That is a *repair of a known defect*, not
    an invention: we never add a correct answer that wasn't there, we only refuse to
    leave two.
    """
    if not isinstance(raw, list):
        return []
    cleaned: list[dict] = []
    seen_correct = False
    for i, opt in enumerate(raw):
        if not isinstance(opt, dict):
            continue
        text = str(opt.get("text", "") or "").strip()[:MAX_OPTION_CHARS]
        if not text:
            continue
        is_correct = bool(opt.get("is_correct"))
        if is_correct and seen_correct:
            is_correct = False          # second "correct" is a defect, not a choice
        seen_correct = seen_correct or is_correct
        cleaned.append(
            {
                "label": "ABCD"[i] if i < 4 else str(i),
                "text": text,
                "is_correct": is_correct,
            }
        )
    return cleaned


#: Filler that must not count when comparing two option texts for ambiguity.
#:
#: Deliberately GRAMMATICAL words only. Numbers and quantifiers are left in on
#: purpose: in physics "two newtons" and "six newtons" are different answers, and a
#: stopword list that strips the digits would collapse them into the same token and
#: reject a perfectly good question. Stripping "the" (so "the acceleration" is seen as
#: "acceleration") is the job; stripping "two" is overreach.
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "these", "those", "are", "was", "were",
    "from", "which", "when", "where", "while", "then", "than", "into", "onto", "also",
    "such", "its", "it", "is", "of", "in", "on", "at", "to", "by", "as", "be", "or",
    "an", "can", "not", "but",
}


def content_words(text: str) -> set[str]:
    """Content words only — filler stripped, so 'the acceleration' == 'acceleration'."""
    return tokenize(text) - STOPWORDS


def _clamp_int(value: object, low: int, high: int, default: int) -> int:
    try:
        n = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(low, min(high, n))


# ---------------------------------------------------------------------------
# Gate 1 — structural validation (deterministic)
# ---------------------------------------------------------------------------


def validate(item: DraftItem) -> list[str]:
    """Return a list of defects. Empty means the item is well-formed."""
    problems: list[str] = []

    if len(item.stem_en) < 15:
        problems.append("stem is too short to be a question")
    if not item.stem_en.endswith(("?", ".", "…", "_")):
        problems.append("stem is not punctuated as a question")

    if item.item_type == "mcq":
        if len(item.options) != 4:
            problems.append(f"MCQ needs 4 options, got {len(item.options)}")
        correct = [o for o in item.options if o["is_correct"]]
        if len(correct) != 1:
            problems.append(
                f"MCQ needs exactly one correct option, got {len(correct)}"
            )
        texts = [o["text"].strip().lower() for o in item.options]
        if len(set(texts)) != len(texts):
            problems.append("MCQ has duplicate option text")
        if len(set(texts)) == 1:
            problems.append("MCQ options are all identical")
        for o in item.options:
            if len(o["text"].strip()) == 0:
                problems.append("MCQ has an empty option")
        if correct and not item.answer_en:
            item.answer_en = correct[0]["text"]
    else:
        if not item.answer_en:
            problems.append("written item has no model answer")
        elif len(item.answer_en) < 12:
            problems.append("model answer is too short to mark against")
        if item.item_type == "long" and len(item.answer_en or "") < 40:
            problems.append("long-answer item needs a fuller model answer")

    if item.grounding_quote and len(item.grounding_quote) < 25:
        item.grounding_quote = ""

    return problems


# ---------------------------------------------------------------------------
# Gate 2 — the judge (a different provider instance)
# ---------------------------------------------------------------------------

JUDGE_SYSTEM = (
    "You are a strict examiner marking machine-generated exam questions for a "
    "Pakistani school. You reject anything you cannot verify. You reply in JSON only."
)

JUDGE_TEMPLATE = """Review this {item_type} question for {class_level} {subject} paper.

<passage>
{passage}
</passage>

QUESTION:
{stem}

{options_block}
MODEL ANSWER:
{answer}

Decide:
- "grounded": is the answer supported by the passage above? (true/false)
- "self_contained": can a student answer it from the passage alone, without outside
  knowledge or missing context? (true/false)
- "unambiguous": is there exactly one defensible answer? (true/false)
- "notes": one short sentence for the teacher, naming the defect if you reject.

Reply with JSON only:
{{"grounded": true, "self_contained": true, "unambiguous": true, "notes": "..."}}
"""


def judge(
    item: DraftItem,
    *,
    provider,
    passage: str,
    class_level: int,
    subject: str,
) -> tuple[bool, str]:
    """Ask a *different* model whether this item is worth a teacher's time.

    Returns `(passes, notes)`. A provider that cannot be reached is treated as a
    rejection — the safe direction. Silence is not approval.
    """
    from app.ai.base import extract_json_object

    options_block = ""
    if item.item_type == "mcq" and item.options:
        lines = "\n".join(
            f"{o['label']}. {o['text']}{'  <-- marked correct' if o['is_correct'] else ''}"
            for o in item.options
        )
        options_block = f"OPTIONS:\n{lines}\n\n"

    prompt = JUDGE_TEMPLATE.format(
        item_type=item.item_type,
        class_level=class_label(class_level),
        subject=subject,
        passage=passage[:3000],
        stem=item.stem_en,
        options_block=options_block,
        answer=item.answer_en or "(none)",
    )

    # The deterministic grounding check runs for EVERY provider, including real ones.
    # A model asked "is this grounded?" will sometimes say yes about text it just
    # generated; an arithmetic overlap check will not. Belt and braces, and the cheap
    # check is the one that cannot be charmed.
    ratio = grounding_ratio(item.answer_en or item.stem_en, passage)
    if ratio < MIN_GROUNDING:
        return False, (
            f"not grounded in the supplied passage "
            f"({ratio:.0%} of the answer's terms appear in it)"
        )

    try:
        raw = provider.complete(system=JUDGE_SYSTEM, user=prompt, temperature=0.0)
    except Exception as exc:  # provider unreachable, malformed, rate-limited...
        return False, f"judge unavailable — held for human review ({exc})"

    data = extract_json_object(raw)
    if not isinstance(data, dict):
        return False, "judge returned no verdict — held for human review"

    flags = {
        "grounded": bool(data.get("grounded")),
        "self_contained": bool(data.get("self_contained")),
        "unambiguous": bool(data.get("unambiguous")),
    }
    notes = str(data.get("notes", "") or "").strip()[:400]
    if not all(flags.values()):
        failed = ", ".join(k.replace("_", " ") for k, v in flags.items() if not v)
        detail = f"judge rejected: {failed}"
        return False, f"{detail}. {notes}".strip() if notes else detail
    return True, notes or f"judge accepted ({ratio:.0%} grounded)"


# ---------------------------------------------------------------------------
# Gate 3 — dedupe against the bank
# ---------------------------------------------------------------------------


def nearest_neighbour(item: DraftItem, existing: list[tuple[str, str]]) -> tuple[float, str | None]:
    """Closest existing question, by the same token-overlap measure the bank already
    uses for its own duplicate scan (risk register D-02) — so "is this a duplicate?"
    is answered identically whether the item was imported, authored or generated."""
    mine = tokenize(item.stem_en)
    if not mine:
        return 0.0, None
    best, best_code = 0.0, None
    for code, stem in existing:
        theirs = tokenize(stem or "")
        if not theirs:
            continue
        score = len(mine & theirs) / len(mine | theirs)
        if score > best:
            best, best_code = score, code
    return best, best_code


def is_duplicate(score: float, threshold: float | None = None) -> bool:
    limit = AI_DEDUPE_THRESHOLD if threshold is None else threshold
    return score >= limit
