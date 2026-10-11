"""Slice 6 — AI question generation, provider-agnostic and gated on human approval.

    from app.ai.pipeline import run_generation, GenerationRequest

Nothing here lets a generated question reach a paper on its own. A draft is created
with `status='draft'`, which `QuestionRepository.visible_to` excludes from the bank and
from every generator draw. The only path into the bank is `approve_ai_draft`, which a
human calls from the review screen.

If you are adding a provider: implement `complete(system, user, temperature) -> str` and
`info` (see `base.py`), then register it in `providers.get_provider`. Nothing else in the
codebase should need to know.
"""
from __future__ import annotations

__all__ = ["pipeline", "providers", "validation", "grounding", "base"]
