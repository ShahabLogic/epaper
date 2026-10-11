"""The two providers that ship, and the registry that hands one out.

`OfflineProvider` is the one that runs here, and it deserves an honest description:

    It is a deterministic extraction-and-cloze system over the source text you give
    it. It is not a language model, it does not understand physics, and it will not
    produce anything a careful teacher would call a good exam question on its own.

It exists for three reasons that are each worth having:

  1. **The pipeline is testable.** Every downstream stage — parsing, structural
     validation, the judge, grounding, dedupe, the approval gate — is exercised
     end to end without a network call or a bill, and reproducibly: same input,
     same output, forever.
  2. **The feature is demoable before anyone pays.** A school can watch a draft
     arrive, see it rejected for being a duplicate, approve one, and print a paper
     containing it — all with zero configuration.
  3. **Air-gapped and self-host deployments work.** Setting `AI_BASE_URL` at an
     on-premise Ollama box is a config change; nothing else moves.

It is named `offline` in the UI and labelled "not a language model" wherever a human
sees it, because the one thing this slice must not do is pass template output off as
the work of a model.
"""
from __future__ import annotations

import logging

import hashlib
import json
import re

from app.ai.base import ProviderError, ProviderInfo, jaccard, tokenize
from app.ai.grounding import grounding_ratio
log = logging.getLogger("paperdesk.ai.providers")

from app.config import (
    AI_BASE_URL,
    AI_MODEL,
    AI_JUDGE_MODEL,
    AI_MODEL,
    AI_PROVIDER,
    AI_TIMEOUT_SECONDS,
)


# ---------------------------------------------------------------------------
# 1. Offline — deterministic, no network, no key
# ---------------------------------------------------------------------------

#: Words too generic to be the *point* of a question when we pick what to ask about.
_STOP = {
    "the", "and", "for", "with", "that", "this", "are", "was", "were", "from",
    "which", "when", "then", "than", "into", "also", "such", "its", "it", "is",
    "of", "in", "on", "at", "to", "by", "as", "be", "or", "an", "a", "can",
    "called", "known", "used", "using", "has", "have", "its", "their", "there",
    "these", "those", "will", "would", "should", "could", "may", "might", "must",
}


def _sentences(text: str) -> list[str]:
    """Split into sentences, keeping only ones substantial enough to ask about."""
    parts = re.split(r"(?<=[.!?])\s+", (text or "").replace("\n", " ").strip())
    out = []
    for p in parts:
        cleaned = " ".join(p.split())
        if 40 <= len(cleaned) <= 400:
            out.append(cleaned)
    return out


def _key_terms(sentence: str) -> list[str]:
    """Content words in a sentence, rarest-first by length (a crude salience proxy)."""
    words = [
        w for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", sentence)
        if w.lower() not in _STOP
    ]
    return sorted(set(words), key=lambda w: (-len(w), w))


class OfflineProvider:
    """Deterministic item extraction over a supplied passage. Not a language model.

    Given the same passage, options and count it returns byte-identical output, which
    is exactly what makes the rest of the pipeline provable.
    """

    def __init__(self, model: str = "offline-deterministic-v1") -> None:
        self._model = model

    @property
    def info(self) -> ProviderInfo:
        return ProviderInfo(
            name="offline",
            model=self._model,
            is_real_model=False,
            note=(
                "Deterministic extraction over the passage you supplied — not a language "
                "model. It does not understand the subject. Every item it produces is a "
                "draft you must read before it can be used."
            ),
        )

    def complete(self, *, system: str, user: str, temperature: float = 0.7) -> str:
        # The passage is carried in the user message between markers by the prompt
        # builder; pulling it back out keeps this provider honest about the fact that
        # it can only work with what it was given.
        match = re.search(r"<passage>(.*?)</passage>", user, re.S)
        passage = match.group(1) if match else ""
        want_match = re.search(r"Produce\s+(\d+)", user)
        want = int(want_match.group(1)) if want_match else 3
        kind_match = re.search(r"item type:\s*(\w+)", user)
        kind = (kind_match.group(1) if kind_match else "mcq").lower()

        seed = int(hashlib.sha256(user.encode()).hexdigest()[:8], 16)
        items = self._build(passage, want, kind, seed)
        return json.dumps({"items": items}, indent=2)

    # -- the extraction itself ------------------------------------------------
    def _build(self, passage: str, want: int, kind: str, seed: int) -> list[dict]:
        sentences = _sentences(passage)
        if not sentences:
            return []
        # Deterministic rotation so successive calls with a different seed produce
        # different items rather than the same first sentence every time.
        offset = seed % len(sentences)
        ordered = sentences[offset:] + sentences[:offset]

        items: list[dict] = []
        used_terms: set[str] = set()
        for sentence in ordered:
            if len(items) >= want:
                break
            terms = [t for t in _key_terms(sentence) if t.lower() not in used_terms]
            if not terms:
                continue
            builder = {"mcq": self._mcq, "short": self._short, "long": self._long}.get(kind, self._mcq)
            item = builder(sentence, terms, ordered)
            if item:
                items.append(item)
                used_terms.add(terms[0].lower())
        return items

    def _mcq(self, sentence: str, terms: list[str], all_sentences: list[str]) -> dict | None:
        """A cloze over the sentence: the gap is the term, the options are plausible.

        Distractors are other content words drawn from the *same* passage, which is what
        makes them wrong-but-credible rather than obviously filler — and it is also why
        this output genuinely needs a teacher's eye, since a distractor is occasionally
        defensible. That is a property of the method, not a bug to paper over.
        """
        target = terms[0]
        stem = sentence.replace(target, "______", 1)
        if stem == sentence:  # term not literally present (came from a variant form)
            return None

        others = []
        for s in all_sentences:
            if s == sentence:
                continue
            for t in _key_terms(s):
                if t.lower() != target.lower() and t.lower() not in {o.lower() for o in others}:
                    others.append(t)
            if len(others) >= 12:
                break
        if len(others) < 3:
            return None

        # Three distractors, chosen deterministically and spread through the list so
        # they are not all from the same corner of the passage.
        step = max(1, len(others) // 3)
        distractors = [others[(i * step) % len(others)] for i in range(3)]
        if len({d.lower() for d in distractors}) < 3:
            return None

        options = [{"label": lbl, "text": txt, "is_correct": False}
                   for lbl, txt in zip("ABC", distractors)]
        options.append({"label": "D", "text": target, "is_correct": True})
        # Deterministic shuffle of position, so the key is not always D.
        rotation = (len(target) + len(sentence)) % 4
        options = options[-rotation:] + options[:-rotation] if rotation else options
        letters = "ABCD"
        for i, opt in enumerate(options):
            opt["label"] = letters[i]

        return {
            "item_type": "mcq",
            "stem_en": stem,
            "options": options,
            "answer_en": target,
            "bloom_level": 2,
            "difficulty": "medium",
            "grounding_quote": sentence,
        }

    def _short(self, sentence: str, terms: list[str], _all: list[str]) -> dict | None:
        target = terms[0]
        return {
            "item_type": "short",
            "stem_en": f"State what the passage says about {target}.",
            "answer_en": sentence,
            "bloom_level": 2,
            "difficulty": "easy",
            "grounding_quote": sentence,
        }

    def _long(self, sentence: str, terms: list[str], _all: list[str]) -> dict | None:
        target = terms[0]
        return {
            "item_type": "long",
            "stem_en": f"Explain {target} with reference to the passage, and give one example.",
            "answer_en": sentence,
            "bloom_level": 3,
            "difficulty": "medium",
            "grounding_quote": sentence,
        }


# ---------------------------------------------------------------------------
# 1b. Offline judge — the verifier half of the pair
# ---------------------------------------------------------------------------


class OfflineJudge:
    """Checks an item against the passage it claims to come from. Not a language model.

    This is the "judge with a different model" half of the pipeline, and it is a
    separate object from the generator on purpose: the thing that checks must not be
    the thing that wrote.

    It is not a rubber stamp, and that matters. A judge that always says yes would make
    every downstream gate decorative, so this one rejects on three independent checks:

    * **grounded** — do the answer's content words actually appear in the passage? A
      question whose answer is nowhere in the source was invented, and it fails.
    * **self-contained** — could a student answer it from the passage alone? An item
      that leans on missing context (a pronoun with no antecedent, a term defined
      elsewhere) fails.
    * **unambiguous** — is there exactly one defensible answer? For an MCQ, options
      that overlap heavily with each other are ambiguous, and it fails.

    Each check is arithmetic over the text, not a vibe. It can be wrong, which is the
    other reason a human still has to approve the item.
    """

    #: Below this share of the answer's terms appearing in the passage, reject.
    MIN_GROUNDING = 0.34
    #: Two options this similar to each other make the question ambiguous.
    MAX_OPTION_OVERLAP = 0.6
    #: How much of the question may be off-passage before it needs outside context.
    MIN_STEM_GROUNDING = 0.5

    def __init__(self, model: str = "offline-judge-v1") -> None:
        self._model = model

    @property
    def info(self) -> ProviderInfo:
        return ProviderInfo(
            name="offline",
            model=self._model,
            is_real_model=False,
            note=(
                "Arithmetic verifier — checks the answer against the passage, the "
                "question's self-containment, and whether the options are ambiguous. "
                "Not a language model."
            ),
        )

    def complete(self, *, system: str, user: str, temperature: float = 0.0) -> str:
        passage = self._between(user, "<passage>", "</passage>")
        stem = self._section(user, "QUESTION:", ["OPTIONS:", "MODEL ANSWER:"])
        answer = self._section(user, "MODEL ANSWER:", [])
        options = self._parse_options(user)

        grounded, self_contained, unambiguous, notes = self._verdict(
            passage, stem, answer, options
        )
        return json.dumps(
            {
                "grounded": grounded,
                "self_contained": self_contained,
                "unambiguous": unambiguous,
                "notes": notes,
            }
        )

    # -- parsing the judge prompt back apart --------------------------------
    @staticmethod
    def _between(text: str, start: str, end: str) -> str:
        m = re.search(rf"{re.escape(start)}(.*?){re.escape(end)}", text, re.S)
        return m.group(1).strip() if m else ""

    @staticmethod
    def _section(text: str, heading: str, stop_at: list[str]) -> str:
        m = re.search(rf"{re.escape(heading)}\s*\n(.*?)(?:\n(?:{'|'.join(map(re.escape, stop_at))})|\Z)", text, re.S)
        return m.group(1).strip() if m else ""

    @staticmethod
    def _parse_options(text: str) -> list[tuple[str, str]]:
        block = re.search(r"OPTIONS:\s*\n(.*?)\n\s*\n", text, re.S)
        if not block:
            return []
        out = []
        for line in block.group(1).splitlines():
            m = re.match(r"([A-D])\.\s*(.+?)(?:\s+<-- marked correct)?$", line.strip())
            if m:
                out.append((m.group(1), m.group(2).strip()))
        return out

    # -- the verdict --------------------------------------------------------
    def _verdict(
        self,
        passage: str,
        stem: str,
        answer: str,
        options: list[tuple[str, str]],
    ) -> tuple[bool, bool, bool, str]:
        from app.ai.validation import content_words

        notes: list[str] = []

        # 1. grounded
        answer_ratio = grounding_ratio(answer, passage) if answer else 0.0
        grounded = answer_ratio >= self.MIN_GROUNDING
        if not grounded:
            notes.append(
                f"only {answer_ratio:.0%} of the answer's terms appear in the passage"
            )

        # 2. self-contained — the passage must carry the question too, not just the
        #    answer, or a student is being asked about something they were not given.
        stem_ratio = grounding_ratio(stem.replace("______", ""), passage) if stem else 0.0
        self_contained = stem_ratio >= self.MIN_STEM_GROUNDING
        if not self_contained:
            notes.append(
                f"the question is only {stem_ratio:.0%} supported by the passage, so a "
                f"student could not answer it from this text alone"
            )

        # 3. unambiguous — options that say nearly the same thing make two answers
        #    defensible, which is a broken MCQ even when the key is technically right.
        #
        #    Two ways an option pair is ambiguous, and both are caught:
        #      (a) high overlap of CONTENT words. Filler like "the" is stripped first —
        #          otherwise "acceleration" and "the acceleration" score only 50% and
        #          slip through, which they must not, since they are the same answer.
        #      (b) one option's content words are a subset of another's. "acceleration"
        #          vs "uniform acceleration" is 50% overlap but plainly ambiguous.
        unambiguous = True
        if len(options) >= 2:
            tokens = [content_words(t) for _, t in options]
            worst, pair = 0.0, ("", "")
            for i in range(len(options)):
                for j in range(i + 1, len(options)):
                    a, b = tokens[i], tokens[j]
                    if not a or not b:
                        continue
                    if a <= b or b <= a:      # one is contained in the other
                        worst, pair = 1.0, (options[i][0], options[j][0])
                        break
                    score = len(a & b) / len(a | b)
                    if score > worst:
                        worst, pair = score, (options[i][0], options[j][0])
                if worst >= 1.0:
                    break
            if worst > self.MAX_OPTION_OVERLAP:
                unambiguous = False
                notes.append(
                    f"options {pair[0]} and {pair[1]} say the same thing "
                    f"({worst:.0%} overlap), so more than one answer is defensible"
                )

        if all([grounded, self_contained, unambiguous]):
            note = (
                f"grounded ({answer_ratio:.0%} of the answer's terms are in the passage); "
                f"question is {stem_ratio:.0%} supported by the passage"
            )
        else:
            note = "; ".join(notes)
        return grounded, self_contained, unambiguous, note


# ---------------------------------------------------------------------------
# 2. OpenAI-compatible — one adapter, many vendors
# ---------------------------------------------------------------------------


class OpenAICompatibleProvider:
    """Chat Completions over HTTP.

    Covers OpenAI, Gemini's compatibility gateway, Groq, Together, and any self-hosted
    Ollama/vLLM endpoint, because they all take the same JSON body. Switching vendor is
    a `AI_BASE_URL` + key change, not a code change — which is the whole point of the
    abstraction.

    The key is read from the environment when the call is made. It is never a field on
    this object, never logged, and never appears in a response.

    `httpx` is imported lazily so the offline path never requires it.
    """

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        api_key_env: str = "OPENAI_API_KEY",
    ) -> None:
        self._model = model or AI_MODEL
        self._base_url = base_url or AI_BASE_URL
        self._api_key_env = api_key_env

    @property
    def info(self) -> ProviderInfo:
        return ProviderInfo(
            name="openai-compatible",
            model=self._model,
            is_real_model=True,
            note=f"Chat Completions endpoint at {self._base_url}",
        )

    def complete(self, *, system: str, user: str, temperature: float = 0.7) -> str:
        import os

        import httpx

        key = os.getenv(self._api_key_env, "").strip()
        if not key:
            raise ProviderError(
                f"{self._api_key_env} is not set. Point AI_PROVIDER=offline to use the "
                f"deterministic provider, or set the key to use a model."
            )
        try:
            resp = httpx.post(
                f"{self._base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self._model,
                    "temperature": temperature,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                },
                timeout=AI_TIMEOUT_SECONDS,
            )
        except Exception as exc:  # network, DNS, TLS, timeout
            raise ProviderError(f"could not reach {self._base_url}: {exc}") from exc
        if resp.status_code >= 400:
            # Never echo the body verbatim: it can contain fragments of the key or
            # account detail. Status plus a bounded excerpt is enough to debug.
            raise ProviderError(f"provider returned HTTP {resp.status_code}: {resp.text[:200]}")
        try:
            return resp.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError) as exc:
            raise ProviderError(f"unexpected provider response shape: {exc}") from exc


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


def get_provider(name: str | None = None) -> object:
    """Resolve `AI_PROVIDER` to an instance. Unknown names fall back to offline.

    Falling back rather than raising is deliberate: a typo in an environment variable
    should degrade the feature to "no model configured", which the UI states plainly,
    rather than turn the whole request into a 500.
    """
    which = (name or AI_PROVIDER or "offline").strip().lower()
    if which in {"openai", "openai-compatible", "openai_compatible", "compatible"}:
        return OpenAICompatibleProvider()
    if which in {"offline", "deterministic", "none", "test"}:
        return OfflineProvider()
    return OfflineProvider()


def get_judge_provider(name: str | None = None) -> object:
    """The model that checks the work — deliberately a separate instance.

    The askesis pattern this slice follows is generate -> **judge with a different
    model** -> dedupe. When both roles fall to the same model the check degenerates
    into the author marking its own homework, so the judge gets its own resolution,
    its own model, and (in a real deployment) should point at a different one.

    With the offline provider the judge is a *different object* doing a different job:
    the generator extracts (`OfflineProvider`), the judge verifies (`OfflineJudge`).
    """
    which = (name or AI_PROVIDER or "offline").strip().lower()
    if which in {"openai", "openai-compatible", "openai_compatible", "compatible"}:
        if not AI_JUDGE_MODEL:
            # Refuse rather than fall back. Falling back to the generator's model would
            # leave the judge looking like it works while being the author marking its
            # own homework — the exact failure R-44 exists to prevent, and invisible.
            raise ProviderError(
                "AI_JUDGE_MODEL is not set. The judge must be a DIFFERENT model from "
                "the generator, or the review step means nothing. Set it explicitly — "
                "e.g. AI_JUDGE_MODEL=gpt-4o if AI_MODEL=gpt-4o-mini. If you genuinely "
                "want the same model for both, set AI_JUDGE_MODEL to that model's name "
                "so the choice is on the record rather than assumed."
            )
        if AI_JUDGE_MODEL == AI_MODEL:
            # Allowed, but only when asked for by name — and it is recorded on every
            # run row, so a reviewer can see the check was self-referential.
            log.warning(
                "AI_JUDGE_MODEL is the same as AI_MODEL (%s): the judge is reviewing "
                "its own family of outputs. That is weaker than a cross-model check.",
                AI_MODEL,
            )
        return OpenAICompatibleProvider(model=AI_JUDGE_MODEL)
    return OfflineJudge()


__all__ = [
    "OfflineProvider",
    "OfflineJudge",
    "OpenAICompatibleProvider",
    "ProviderError",
    "get_provider",
    "get_judge_provider",
    "jaccard",
    "tokenize",
]
