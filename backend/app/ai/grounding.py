"""Grounding — making the model answer from *your* chapter, not from its own memory.

An exam question for a Pakistani class 9 physics paper has to match what that class was
actually taught, in the words their book uses. A model asked cold will happily invent a
plausible question about a topic that is not in the chapter, or use a convention the
board does not teach. That is the single most damaging failure this feature can have,
because the output looks right.

So generation is grounded: the supplied text is chunked, the chunk most relevant to the
requested topic is retrieved, and the model is given that passage and told to work from
it and nothing else. Retrieval here is lexical (overlap of content words) rather than
embedding-based, which is a deliberate choice:

* it needs no vector store, no embedding model and no second vendor;
* it is exact, reproducible and inspectable — you can see *why* a chunk was chosen;
* at chapter scale (tens of chunks) it is as good as dense retrieval for this job.

Swapping in embeddings later is a change to this file alone.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.ai.base import tokenize

#: Roughly a paragraph. Long enough to hold a complete thought, short enough that the
#: retrieved passage is specific rather than "the whole chapter".
CHUNK_TARGET_CHARS = 900
CHUNK_MAX_CHARS = 1400


@dataclass(frozen=True)
class Chunk:
    index: int
    text: str
    #: Content words, precomputed once so retrieval over many chunks stays cheap.
    tokens: frozenset[str]

    @property
    def preview(self) -> str:
        return self.text if len(self.text) <= 90 else self.text[:87].rstrip() + "…"

    def __len__(self) -> int:  # so callers can sort by substance
        return len(self.text)


def chunk_text(text: str, target: int = CHUNK_TARGET_CHARS) -> list[Chunk]:
    """Split source text into paragraph-ish chunks, never mid-sentence where avoidable.

    Paragraph breaks are preferred; a single oversized paragraph is further split at
    sentence boundaries so a chunk is never a wall of text.
    """
    cleaned = re.sub(r"[ \t]+", " ", (text or "").replace("\r\n", "\n")).strip()
    if not cleaned:
        return []

    raw_chunks: list[str] = []
    for para in re.split(r"\n\s*\n", cleaned):
        para = para.strip()
        if not para:
            continue
        if len(para) <= CHUNK_MAX_CHARS:
            raw_chunks.append(para)
            continue
        # oversized paragraph: accumulate sentences until we hit the target
        buffer = ""
        for sentence in re.split(r"(?<=[.!?])\s+", para):
            if buffer and len(buffer) + len(sentence) > target:
                raw_chunks.append(buffer.strip())
                buffer = sentence
            else:
                buffer = f"{buffer} {sentence}".strip()
        if buffer.strip():
            raw_chunks.append(buffer.strip())

    out: list[Chunk] = []
    for i, body in enumerate(raw_chunks):
        body = body.strip()
        if len(body) < 40:  # a heading or a stray fragment — not worth asking about
            continue
        out.append(Chunk(index=i, text=body, tokens=frozenset(tokenize(body))))
    return out


def retrieve(chunks: list[Chunk], query: str, top_k: int = 1) -> list[Chunk]:
    """The chunks whose vocabulary best matches the query.

    Scored by the *overlap* of content words, normalised by chunk size so a long chunk
    does not win merely for being long. Chunks scoring zero are dropped — if nothing in
    the chapter is about the requested topic, the honest answer is "no passage found",
    which the pipeline turns into a refusal rather than a fabrication.
    """
    if not chunks:
        return []
    query_tokens = tokenize(query)
    if not query_tokens:
        return chunks[:top_k]

    scored: list[tuple[float, Chunk]] = []
    for chunk in chunks:
        if not chunk.tokens:
            continue
        overlap = len(query_tokens & chunk.tokens)
        if overlap == 0:
            continue
        score = overlap / (len(query_tokens) ** 0.5 * len(chunk.tokens) ** 0.5)
        scored.append((score, chunk))
    scored.sort(key=lambda pair: (-pair[0], pair[1].index))
    return [chunk for _, chunk in scored[:top_k]]


def grounding_ratio(claim: str, passage: str) -> float:
    """How much of `claim` is supported by `passage` — the judge's grounding signal.

    The share of the claim's content words that appear in the passage. A question whose
    answer appears nowhere in the source is either unteachable from that source or was
    invented; either way the judge should reject it.
    """
    claim_tokens = tokenize(claim)
    if not claim_tokens:
        return 0.0
    passage_tokens = tokenize(passage)
    return len(claim_tokens & passage_tokens) / len(claim_tokens)


def extract_pdf_text(data: bytes, max_pages: int = 40) -> tuple[str, int]:
    """Pull text out of an uploaded chapter PDF.

    Returns `(text, pages_read)`. Uses PyMuPDF, already a dependency for the paper
    renderer. Scanned PDFs yield little or no text — the caller checks for that and
    says so rather than generating questions from nothing.
    """
    import pymupdf

    parts: list[str] = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        pages = min(len(doc), max_pages)
        for i in range(pages):
            parts.append(doc[i].get_text())
    return "\n\n".join(parts), pages
