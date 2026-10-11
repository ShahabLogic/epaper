"""The provider contract — the seam that keeps this app from being married to a vendor.

The plan commits to *"AI generation (provider-agnostic: OpenAI/Gemini/self-host)"*. That
promise is only real if there is a single narrow interface every provider implements and
nothing else in the codebase knows which vendor answered. So the contract here is
deliberately small:

    complete(system, user) -> str

That is it. No streaming, no function calling, no vendor-specific parameters in the
signature. A provider that cannot honour that shape is the wrong abstraction, and one
that needs more than that shape should be given more in the *prompt*, not in the API.

Two providers ship (see `providers.py`):

* **OfflineProvider** — deterministic, no network, no key. It is NOT pretending to be a
  language model and must never be described as one. It exists so the pipeline is
  testable, reproducible and demoable in an air-gapped room, and so a school can see the
  whole feature work before anyone pays for a token.
* **OpenAICompatibleProvider** — one adapter covering OpenAI, Gemini's compatibility
  gateway, Groq, Together, and a school's own Ollama/vLLM box, because they all speak
  Chat Completions over HTTP. Selection is a base URL, not a code change.

The credential is read from the environment **at call time** and never stored, logged or
returned. That is why `complete()` takes no key argument: no caller can possess it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


class ProviderError(RuntimeError):
    """A provider could not produce a completion.

    Distinct from a *validation* failure: a provider error means "we did not get an
    answer", whereas a bad question is an answer we chose to reject. The pipeline
    handles them differently and the API reports them differently (502 vs 200-with-
    rejected-items), so they must not be conflated.
    """


@dataclass(frozen=True)
class ProviderInfo:
    """Who answered, for the audit row. Never includes a credential."""

    name: str
    model: str
    is_real_model: bool = False
    #: Shown in the UI so a teacher is never left wondering whether a model actually
    #: wrote the question they are about to approve.
    note: str = ""

    def as_label(self) -> str:
        return f"{self.name}:{self.model}" if self.model else self.name


@runtime_checkable
class LLMProvider(Protocol):
    """One method. Implement it and you are a provider."""

    @property
    def info(self) -> ProviderInfo: ...

    def complete(self, *, system: str, user: str, temperature: float = 0.7) -> str:
        """Return raw text. Raise `ProviderError` if no answer could be obtained."""
        ...


# ---------------------------------------------------------------------------
# Response parsing
#
# A model returns prose; we need rows. `strictjson` is deliberately intolerant: an
# unparseable answer is a REJECTED item, never a guessed one. The pipeline's integrity
# depends on this — the moment a parser starts inventing fields to make a bad answer
# fit, it is laundering model output as validated content.
# ---------------------------------------------------------------------------


def extract_json_object(text: str) -> dict | list | None:
    """Pull the first balanced JSON value out of a model's reply.

    Models wrap JSON in prose and markdown fences even when told not to, so we find the
    outermost `{` or `[` and balance braces rather than trusting a regex. Returns None
    when the text cannot be parsed — callers must treat that as a rejection.
    """
    if not text:
        return None
    start = None
    opener = ""
    for i, ch in enumerate(text):
        if ch in "{[":
            start, opener = i, ch
            break
    if start is None:
        return None
    closer = "}" if opener == "{" else "]"
    depth = 0
    in_string = False
    escaped = False
    for j in range(start, len(text)):
        ch = text[j]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                import json

                try:
                    return json.loads(text[start : j + 1])
                except ValueError:
                    return None
    return None


def tokenize(text: str) -> set[str]:
    """Content words, for grounding and duplicate checks.

    Shared with the repository's duplicate scan so "is this a duplicate of something we
    already have?" is answered the same way everywhere (risk register D-02).
    """
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) > 2}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)
