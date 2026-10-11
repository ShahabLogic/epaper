"""Export obligations — the ONE place the licence duties are written down.

`docs/03-seed-content-strategy-FINAL.md` §3.3 makes three things binding on **every
artefact a school can hand to a student**, not just the PDF:

  1. the attribution string, wherever third-party content appears;
  2. the "About This Paper" record — every dataset used, its licence and its link;
  3. the Tier B disclosure — the pool's state for that school, printed even when the
     paper draws none of it.

Slice 5 adds two more artefacts (DOCX and QTI), which is exactly the moment those
duties tend to silently diverge across formats. So the *facts* live here once, and the
three renderers (PDF, DOCX, QTI) each present them in their own idiom. A renderer may
lay them out differently; it may not decide for itself what they say.

This module is deliberately dependency-free apart from `app.config`: it is imported by
renderers and by the tests that assert the obligations survive.

===============================================================================
 READ THIS BEFORE YOU EDIT ANY EXPORTER                        (see R-41)
===============================================================================

This file is the single source of truth for BOTH:

  * the licence **facts**  — which sources are in the paper, which licence each
    carries, whether Tier B is on, whether AI content is present; AND
  * the licence **prose**  — the sentences that disclose those facts.

**A template or exporter must import the prose from here. It must never restate it.**

Why this is spelled out: Slice 5 centralised the facts but left the PDF's Jinja
template holding its own copy of the words. When Slice 6 added a fourth provenance
case (AI-generated), the DOCX and QTI picked the change up automatically and the PDF
did not — it went on printing "All items are original, authored works" on a paper that
contained model output. Untrue, in the footer of every page, on the artefact a parent
actually reads.

The lesson: **centralising the facts is not enough, because it is the words that
drift.** A renderer that keeps its own sentence will keep it faithfully forever,
including on the day it becomes false.

`tests/test_export_obligations_single_source.py` enforces this by grepping every
template and exporter for licence prose and failing the build if any is found.
If that test fails on your change, the fix is to import from here — not to add an
exception to the test.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.cognitive import disclosure
from app.config import TIER_A_FOOTER_ATTRIBUTION

# The single URL every artefact points at for the full record.
LICENSES_URL = "/licenses"

#: Printed wherever a question from a third-party pool appears (confirmed Tier B spec).
TIER_B_BADGE = "Third-party source — not board-verified. School accepts responsibility."

#: The heading over the About This Paper block. Centralised for the same reason as the
#: prose: three exporters each writing their own copy is three copies to keep in step.
ABOUT_HEADING = "About This Paper — Sources & Licences"

#: Slice 6. An AI-generated item carries no third-party rights — nothing is owed to
#: anyone for it. The duty here is the opposite one: DO NOT LET IT PASS AS A BOARD
#: QUESTION. A parent, a moderator or a board official reading this paper is entitled
#: to know that some items were drafted by a model and checked by this school's
#: teacher, so it is stated in the footer and again in full on the About page.
AI_CLAUSE = "Contains AI-generated item(s), reviewed and approved by a teacher at this school."

# ---- Slice 2.5: takedown ----------------------------------------------------------
# A rights-holder asks for their question to be withdrawn. The paper the teacher
# already made is NOT deleted — they lose a question, not their work — but the next
# export must not print the withdrawn text, not in the body, not in the answer key,
# and not in a QTI package that would quietly re-publish it.
#
# These three sentences are here for the same reason every other sentence in this
# module is: three exporters each writing their own wording is three wordings, and
# the one nobody remembers to update is the one that leaks the content back.
REMOVED_NOTICE = (
    "Content removed. This question was withdrawn at the request of the "
    "rights-holder and is no longer shown."
)
#: What the answer key and any auto-marked artefact show instead of the answer.
REMOVED_ANSWER = "— (content removed)"
#: Shown on the About This Paper page, so the absence of an item is explained rather
#: than looking like a printing fault.
REMOVED_ABOUT = (
    "{n} question(s) on this paper were withdrawn at the request of a rights-holder "
    "and are no longer shown. The remainder of the paper is unchanged."
)


def item_removed(item) -> bool:
    """True when the paper slot points at a question that has been purged.

    `item` is a `PaperQuestion`. The check is on the SLOT, not on the question: a
    purged question stays in the database (papers reference it, the audit trail needs
    it), so asking the question would not tell an exporter what to print — asking the
    slot does.
    """
    return getattr(item, "source_removed_at", None) is not None


@dataclass
class SourceUse:
    """One distinct dataset/source used by a paper, with the counts and links."""

    dataset: str
    url: str | None
    license: str
    license_url: str | None
    upstream: str | None
    count: int = 0

    @property
    def label(self) -> str:
        return f"{self.dataset} ({self.upstream})" if self.upstream else self.dataset


@dataclass
class Obligations:
    """Everything an exporter must be able to state about a paper."""

    sources: list[SourceUse] = field(default_factory=list)
    contains_tier_a: bool = False
    contains_tier_b: bool = False
    tier_b_enabled: bool = False
    tier_b_upstreams: list[str] = field(default_factory=list)
    #: Slice 6 — approved AI items on this paper, and how many.
    contains_ai: bool = False
    ai_count: int = 0
    #: Slice 2.5 — slots whose question was withdrawn after the paper was made.
    removed_count: int = 0
    #: Package B — the graduated cognitive-matching disclosure (see app.cognitive.disclosure)
    cognitive: dict = field(default_factory=dict)
    licenses_url: str = LICENSES_URL

    @property
    def contains_removed(self) -> bool:
        return self.removed_count > 0

    @property
    def removed_about(self) -> str:
        return REMOVED_ABOUT.format(n=self.removed_count)

    @property
    def summary_lines(self) -> list[str]:
        """The short yes/no disclosure a package manifest or plain-text record carries.

        Slice 6 found these three sentences living in `qti.py`, restating the dataset
        name and the licence in the exporter's own words — a second copy of prose that
        would not have noticed a fourth provenance case (see R-41). They belong here
        with the rest of the words.
        """
        from app.config import TIER_A_DATASET_LABEL
        return [
            f"Contains questions from {TIER_A_DATASET_LABEL}: "
            f"{'yes' if self.contains_tier_a else 'no'}",
            f"Contains Tier B third-party content: "
            f"{'yes' if self.contains_tier_b else 'no'}",
            f"Tier B pool enabled for this school at export time: "
            f"{'yes' if self.tier_b_enabled else 'no'}",
            f"Contains AI-generated items (teacher-approved): "
            f"{'yes' if self.contains_ai else 'no'}",
            f"Contains content withdrawn at a rights-holder's request: "
            f"{'yes' if self.contains_removed else 'no'}",
        ]

    @property
    def footer_attribution(self) -> str | None:
        """The string for the repeating footer, or None when nothing is owed.

        A Tier B paper still names its upstream even though it owes no CC-BY
        attribution: `TIER_A_FOOTER_ATTRIBUTION` covers the dataset licence, and the
        third-party clause is appended so the footer is never silent about it.
        """
        parts = []
        if self.contains_tier_a:
            parts.append(TIER_A_FOOTER_ATTRIBUTION)
        if self.contains_tier_b:
            upstreams = ", ".join(self.tier_b_upstreams) or "third-party source"
            parts.append(f"Tier B content: {upstreams} ({TIER_B_BADGE})")
        if self.contains_ai:
            parts.append(AI_CLAUSE)
        return " ".join(parts) if parts else None

    @property
    def about_paragraphs(self) -> list[str]:
        """The About This Paper prose, identical in every format."""
        out: list[str] = []
        # Package B: when every cognitive tag on the paper is our inference, the About
        # block leads with that, before any licence text.
        if self.cognitive.get("lead"):
            out.append(self.cognitive["lead"])
        if self.contains_tier_a:
            out.append(
                "Attribution: This paper contains questions from UrduMMLU, licensed "
                f"CC-BY-4.0. Full licence record: {self.licenses_url}/urdummlu"
            )
            out.append(TIER_A_FOOTER_ATTRIBUTION)
        elif self.contains_ai:
            # Not "all items are authored works" — a model drafted some of them. Saying
            # so here is the whole point: the absence of a licence obligation must not
            # be allowed to read as a claim of human authorship.
            out.append(
                "This paper contains no third-party dataset content. Its items are a mix "
                "of work authored by this school's teachers and items generated with AI "
                "assistance and approved by a teacher (see below)."
            )
        else:
            out.append(
                "This paper contains no third-party dataset content. All items are "
                "original, authored works."
            )

        if self.contains_tier_b:
            out.append(
                "Tier B pools (third-party sources): this paper CONTAINS questions drawn "
                f"from a Tier B pool. {TIER_B_BADGE} Upstream source(s): "
                f"{', '.join(self.tier_b_upstreams) or 'third-party source'}."
            )
        elif self.tier_b_enabled:
            out.append(
                "Tier B pools (third-party sources) are enabled for this school; this "
                "paper happens not to draw on them."
            )
        else:
            out.append(
                "Tier B pools (third-party sources) are disabled for this school. No "
                "question on this paper comes from a third-party pool."
            )

        if self.contains_ai:
            out.append(
                f"AI-generated content: {self.ai_count} of the questions on this paper "
                f"were drafted by a language model, checked by an automated judge "
                f"against the source text they were generated from, and then reviewed "
                f"and approved by a teacher at this school. They are not board "
                f"questions and carry no board endorsement."
            )

        if self.contains_removed:
            out.append(self.removed_about)

        out.append(f"Complete licence record for every dataset: {self.licenses_url}")
        out.extend(self.cognitive.get("lines", []))
        return out


def collect_sources(paper) -> list[SourceUse]:
    """Every distinct dataset/source used in this paper, commonest first."""
    seen: dict[str, SourceUse] = {}
    for sec in paper.sections:
        for item in sec.items:
            q = item.question
            key = f"{q.source_dataset}|{q.upstream_source_name or ''}"
            if key in seen:
                seen[key].count += 1
                continue
            seen[key] = SourceUse(
                dataset=q.source_dataset,
                url=q.source_url,
                license=q.license,
                license_url=q.license_url,
                upstream=q.upstream_source_name,
                count=1,
            )
    return sorted(seen.values(), key=lambda s: -s.count)


def obligations_for(paper) -> Obligations:
    """Derive a paper's obligations once; every exporter consumes the result."""
    sources = collect_sources(paper)
    upstreams: list[str] = []
    contains_tier_a = contains_tier_b = False
    ai_count = 0
    removed_count = 0
    for sec in paper.sections:
        for item in sec.items:
            q = item.question
            # A withdrawn item still counts towards what this paper DREW FROM — the
            # source table is the historical record of the paper, and silently
            # dropping the row would make the About page less true, not more. What
            # must disappear is the question text, and `removed_count` is what makes
            # the exporter remove it.
            if item_removed(item):
                removed_count += 1
            if q.tier == "A":
                contains_tier_a = True
            elif q.tier == "B":
                contains_tier_b = True
                name = q.upstream_source_name or "third-party source"
                if name not in upstreams:
                    upstreams.append(name)
            # source_type survives approval on purpose: an approved AI item is still
            # an AI item, and a paper containing one must still say so.
            if (getattr(q, "source_type", "") or "").lower() in {"ai", "ai_generated"}:
                ai_count += 1
    return Obligations(
        sources=sources,
        contains_tier_a=contains_tier_a,
        contains_tier_b=contains_tier_b,
        tier_b_enabled=bool(paper.tier_b_enabled),
        tier_b_upstreams=upstreams,
        contains_ai=ai_count > 0,
        ai_count=ai_count,
        removed_count=removed_count,
        cognitive=disclosure(getattr(paper, "cognitive_report", None)),
    )
