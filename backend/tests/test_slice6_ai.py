"""Slice 6 — AI generation: the pipeline gates, and the approval gate that matters most.

The property this file exists to defend:

    A generated question cannot reach a question bank or a printed paper unless a
    human approved it.

Everything else — parsing, grounding, the judge, dedupe, provider abstraction — is in
service of making that human's decision an informed one. So the tests below are ordered
by how much damage a failure would do, starting with the gate itself.

The offline provider is used throughout, which is the point of having one: every test
here is deterministic, needs no network, and costs nothing.

Run with the API stopped and a clean DB:
    rm -f slice1.db && python3 -m pytest tests/test_slice6_ai.py -q
"""
from __future__ import annotations

import os
import pathlib
import sys
import tempfile

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

_DB = pathlib.Path(tempfile.gettempdir()) / "test_slice6.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_DB}"
if _DB.exists():
    _DB.unlink()

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    """Entering the client runs the app's startup hook, which seeds a clean DB."""
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def teacher(client):
    return _login(client)


def _login(c, email="teacher@school.pk", password="physics123"):
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


PASSAGE = (
    "Newton's second law of motion states that the acceleration of an object is directly "
    "proportional to the net force acting on it and inversely proportional to its mass. "
    "The relationship is written as force equals mass times acceleration, and the SI unit "
    "of force is the newton. A body of mass two kilograms accelerating at three metres "
    "per second squared experiences a net force of six newtons. Momentum is defined as "
    "the product of mass and velocity, and it is a vector quantity measured in kilogram "
    "metres per second. The law of conservation of momentum states that the total momentum "
    "of an isolated system remains constant provided no external force acts upon it. "
    "Friction is a force that opposes the relative motion of two surfaces in contact. "
    "The coefficient of friction depends on the nature of the two surfaces in contact."
)


def generate(c, headers, **over):
    payload = {
        "class_level": 9,
        "subject": "Physics",
        "chapter_no": 3,
        "item_type": "mcq",
        "count": 4,
        "source_kind": "text",
        "source_text": PASSAGE,
        "topic": "force momentum friction",
    }
    payload.update(over)
    return c.post("/api/ai/generate", json=payload, headers=headers)


# ===========================================================================
# 1. THE GATE — a draft must be unreachable until a human approves it
# ===========================================================================


def test_generate_lands_drafts_not_bank_rows(client):
    """The whole safety property in one test: new items are drafts, not questions."""
    h = _login(client)
    r = generate(client, h, count=3)
    assert r.status_code == 200, r.text[:300]
    body = r.json()
    assert body["generation"]["kept_count"] >= 1, f"run kept nothing: {body['generation']}"
    for draft in body["drafts"]:
        assert draft["status"] == "draft", draft
        assert draft["badge"]["label"] == "AI-generated"


def test_a_draft_is_invisible_in_the_question_bank(client):
    h = _login(client)
    before = {q["code"] for q in client.get(
        "/api/questions?class_level=9&subject=Physics&item_type=mcq", headers=h).json()}
    body = generate(client, h, count=3).json()
    after = {q["code"] for q in client.get(
        "/api/questions?class_level=9&subject=Physics&item_type=mcq", headers=h).json()}
    drafts = {d["code"] for d in body["drafts"]}
    assert drafts, "no drafts produced; cannot test visibility"
    assert not (drafts & after), f"drafts leaked into the bank: {drafts & after}"
    assert not (drafts & before)


def test_a_draft_cannot_be_drawn_onto_a_paper(client):
    """The other half: the generator's pool excludes drafts, so no paper prints one."""
    h = _login(client)
    body = generate(client, h, count=3).json()
    draft_codes = {d["code"] for d in body["drafts"]}
    assert draft_codes

    paper = client.post("/api/papers/generate", headers=h, json={
        "pattern_code": "PB-BISE-C9-PHY",
        "session_label": "Slice 6 gate probe",
        "school_name": "Demo School",
    })
    assert paper.status_code == 201, paper.text[:300]
    used = {i["code"] for sec in paper.json()["sections"] for i in sec["items"]}
    assert not (draft_codes & used), f"a draft reached a printed paper: {draft_codes & used}"


def test_drafts_are_visible_only_through_the_review_queue(client):
    h = _login(client)
    body = generate(client, h, count=3).json()
    codes = {d["code"] for d in body["drafts"]}
    queue = {d["question"]["code"] for d in client.get("/api/ai/drafts", headers=h).json()}
    assert codes <= queue, "drafts produced but not listed in the review queue"


def test_approving_moves_it_into_the_bank_and_keeps_the_ai_badge(client):
    """Approval is admission to the bank, not laundering of provenance."""
    h = _login(client)
    body = generate(client, h, count=2).json()
    draft = body["drafts"][0]

    r = client.post(f"/api/ai/drafts/{draft['id']}/approve", headers=h)
    assert r.status_code == 200, r.text
    approved = r.json()
    assert approved["status"] == "approved"
    # the badge survives approval — this is the point of source_type
    assert approved["badge"]["label"] == "AI-generated"

    bank = {q["code"] for q in client.get(
        "/api/questions?class_level=9&subject=Physics&item_type=mcq", headers=h).json()}
    assert approved["code"] in bank

    queue = {d["question"]["code"] for d in client.get("/api/ai/drafts", headers=h).json()}
    assert approved["code"] not in queue, "still listed as a draft after approval"


def test_rejecting_deletes_it_outright(client):
    h = _login(client)
    draft = generate(client, h, count=1).json()["drafts"][0]
    r = client.delete(f"/api/ai/drafts/{draft['id']}", headers=h)
    assert r.status_code == 204, r.text
    queue = {d["question"]["id"] for d in client.get("/api/ai/drafts", headers=h).json()}
    assert draft["id"] not in queue


# ===========================================================================
# 2. Tenancy and role gates
# ===========================================================================


def test_another_school_cannot_see_approve_or_delete_our_drafts(client):
    """404, never 403 — the app must not confirm another school's rows exist."""
    mine = _login(client, "teacher@school.pk")
    theirs = _login(client, "teacher@second.pk", "physics123")

    draft = generate(client, mine, count=1).json()["drafts"][0]

    assert client.get("/api/ai/drafts", headers=theirs).json() == []
    assert client.post(f"/api/ai/drafts/{draft['id']}/approve", headers=theirs).status_code == 404
    assert client.delete(f"/api/ai/drafts/{draft['id']}", headers=theirs).status_code == 404
    # and it survived
    assert draft["id"] in {d["question"]["id"]
                           for d in client.get("/api/ai/drafts", headers=mine).json()}


def test_students_cannot_generate_or_review(client):
    student = _login(client, "student@school.pk", "student123")
    assert client.get("/api/ai/drafts", headers=student).status_code == 403
    assert generate(client, student, count=1).status_code == 403


def test_no_token_is_rejected(client):
    assert client.get("/api/ai/drafts").status_code == 401
    assert client.post("/api/ai/generate", json={"source_text": PASSAGE}).status_code == 401


# ===========================================================================
# 3. The pipeline's own gates
# ===========================================================================


def test_the_judge_rejects_an_answer_that_is_not_in_the_passage(client):
    """A model that invents an answer must not get it into the bank."""
    from app.ai.providers import OfflineJudge
    from app.ai.validation import DraftItem, judge

    item = DraftItem(
        item_type="mcq",
        stem_en="Which organelle synthesises insulin in the cell?",
        answer_en="mitochondria",
        options=[
            {"label": "A", "text": "mitochondria", "is_correct": True},
            {"label": "B", "text": "ribosome", "is_correct": False},
            {"label": "C", "text": "nucleus", "is_correct": False},
            {"label": "D", "text": "vacuole", "is_correct": False},
        ],
    )
    passes, notes = judge(item, provider=OfflineJudge(), passage=PASSAGE,
                          class_level=9, subject="Physics")
    assert not passes
    assert "ground" in notes.lower()


def test_the_judge_accepts_a_grounded_question(client):
    """And does not reject everything — a judge that always says no is also useless."""
    from app.ai.providers import OfflineJudge
    from app.ai.validation import DraftItem, judge

    item = DraftItem(
        item_type="mcq",
        stem_en="A body of mass two kilograms accelerates at three metres per second "
                "squared. What net force acts on it?",
        answer_en="six newtons",
        options=[
            {"label": "A", "text": "two newtons", "is_correct": False},
            {"label": "B", "text": "six newtons", "is_correct": True},
            {"label": "C", "text": "momentum", "is_correct": False},
            {"label": "D", "text": "friction", "is_correct": False},
        ],
    )
    passes, _ = judge(item, provider=OfflineJudge(), passage=PASSAGE,
                      class_level=9, subject="Physics")
    assert passes


def test_the_judge_rejects_options_that_say_the_same_thing(client):
    from app.ai.providers import OfflineJudge
    from app.ai.validation import DraftItem, judge

    item = DraftItem(
        item_type="mcq",
        stem_en="Force equals mass times what?",
        answer_en="acceleration",
        options=[
            {"label": "A", "text": "acceleration", "is_correct": True},
            {"label": "B", "text": "the acceleration", "is_correct": False},
            {"label": "C", "text": "momentum", "is_correct": False},
            {"label": "D", "text": "friction", "is_correct": False},
        ],
    )
    passes, notes = judge(item, provider=OfflineJudge(), passage=PASSAGE,
                          class_level=9, subject="Physics")
    assert not passes
    assert "option" in notes.lower()


def test_a_generated_item_that_duplicates_the_bank_is_rejected(client):
    """Closed-form dedupe proof.

    The offline provider is deterministic, so the same passage produces the same items
    twice. Generate once, approve one item into the bank, generate again from the same
    passage: that same item must now be refused as a duplicate of the bank.

    This is the guard against the bank slowly filling with paraphrases of itself — the
    failure mode that makes an "AI question bank" worthless within a term.
    """
    h = _login(client)
    first = generate(client, h, count=3).json()
    target = first["drafts"][0]
    approved = client.post(f"/api/ai/drafts/{target['id']}/approve", headers=h)
    assert approved.status_code == 200, approved.text
    assert target["stem_en"]

    second = generate(client, h, count=3).json()
    gen = second["generation"]
    rejected_stems = [r["stem"] for r in gen["rejected"]]

    # the approved item's stem must have been refused on the second pass
    assert any(target["stem_en"][:50] in stem for stem in rejected_stems), (
        f"the item we just put in the bank was generated AGAIN.\n"
        f"  stem: {target['stem_en'][:80]}\n"
        f"  rejected: {rejected_stems}"
    )
    duplicate_rejections = [
        r for r in gen["rejected"]
        if any("similar" in reason for reason in r["reasons"])
    ]
    assert duplicate_rejections, f"no rejection cited similarity: {gen['rejected']}"
    for r in gen["rejected"]:
        assert r["reasons"], "a rejection was recorded with no reason"


def test_rejections_are_reported_with_reasons(client):
    h = _login(client)
    r = generate(client, h, count=3)
    gen = r.json()["generation"]
    assert gen["requested_count"] == 3
    assert gen["produced_count"] >= gen["kept_count"]
    assert gen["kept_count"] + gen["rejected_count"] <= gen["produced_count"]
    for rej in gen["rejected"]:
        assert rej["stem"]
        assert rej["reasons"], "silent rejection — the shortfall must be explainable"


def test_a_run_that_keeps_nothing_still_records_why(client):
    """Honest zero. A passage too thin to ask about must not be padded out."""
    h = _login(client)
    r = generate(client, h, count=3, source_text=(
        "Force equals mass times acceleration. " * 30  # long enough, but no variety
    ))
    assert r.status_code == 200, r.text
    gen = r.json()["generation"]
    assert gen["status"] in {"complete", "failed"}
    if gen["status"] == "complete":
        assert gen["kept_count"] == len(r.json()["drafts"])


# ===========================================================================
# 4. The two deliberate refusals
# ===========================================================================


def test_generating_from_a_topic_alone_is_refused(client):
    """With no passage there is nothing to ground against, so we refuse rather than
    let a model invent questions about a chapter it never read."""
    h = _login(client)
    r = generate(client, h, source_kind="topic", source_text="", topic="momentum")
    assert r.status_code == 422
    assert "source text" in r.json()["detail"].lower()


def test_a_passage_that_is_too_short_is_refused(client):
    h = _login(client)
    r = generate(client, h, source_text="too short")
    assert r.status_code == 422
    assert "too short" in r.json()["detail"].lower()


def test_a_non_pdf_upload_is_refused(client):
    h = _login(client)
    r = client.post("/api/ai/generate/upload", headers=h,
                    files={"file": ("notes.txt", b"hello", "text/plain")},
                    data={"class_level": "9"})
    assert r.status_code == 415


# ===========================================================================
# 5. Provider abstraction
# ===========================================================================


def test_the_judge_is_a_different_provider_instance_from_the_generator(client):
    """The check only means something if it is not the author marking its own work."""
    from app.ai.providers import get_judge_provider, get_provider

    assert type(get_provider()) is not type(get_judge_provider())


def test_the_offline_provider_does_not_claim_to_be_a_language_model(client):
    """Honesty is a requirement, not a nicety: the UI says plainly what answered."""
    from app.ai.providers import get_provider

    info = get_provider().info
    assert info.is_real_model is False
    r = client.get("/api/ai/providers", headers=_login(client))
    assert r.status_code == 200
    assert r.json()["is_real_model"] is False
    assert "not a language model" in r.json()["provider"]["note"].lower()


def test_the_offline_provider_is_deterministic(client):
    """Same input, same output — which is what makes the pipeline testable."""
    from app.ai.pipeline import GENERATOR_SYSTEM, GENERATOR_TEMPLATE
    from app.ai.providers import OfflineProvider

    prompt = GENERATOR_TEMPLATE.format(
        count=3, item_type="mcq", class_level=9, subject="Physics", chapter_no=3,
        topic_clause="", shape="", passage=PASSAGE,
    )
    a = OfflineProvider().complete(system=GENERATOR_SYSTEM, user=prompt)
    b = OfflineProvider().complete(system=GENERATOR_SYSTEM, user=prompt)
    assert a == b


def test_the_parser_never_invents_fields_to_make_a_bad_answer_fit(client):
    """An unparseable reply yields NO items — never partial ones."""
    from app.ai.validation import parse_items

    assert parse_items("") == []
    assert parse_items("I'm sorry, I can't help with that.") == []
    assert parse_items("not json at all") == []
    # and a well-formed reply with no usable rows
    assert parse_items('{"items": []}') == []
    assert parse_items('{"items": [{"item_type": "haiku"}]}') == []


def test_a_second_correct_option_is_repaired_not_accepted(client):
    from app.ai.validation import parse_items

    raw = ('{"items":[{"item_type":"mcq","stem_en":"Which one is the unit of force?",'
           '"options":[{"text":"newton","is_correct":true},'
           '{"text":"joule","is_correct":true},'
           '{"text":"watt","is_correct":false},'
           '{"text":"pascal","is_correct":false}],"answer_en":"newton"}]}')
    items = parse_items(raw)
    assert len(items) == 1
    assert sum(1 for o in items[0].options if o["is_correct"]) == 1


# ===========================================================================
# 6. Export obligations — an AI paper must not look like a board paper
# ===========================================================================


def test_a_paper_with_an_approved_ai_item_says_so(client):
    """The licence duty here is not attribution — it is not letting it pass as board work."""
    from app.export.obligations import Obligations

    o = Obligations(contains_ai=True, ai_count=2)
    assert "AI-generated" in (o.footer_attribution or "")
    about = " ".join(o.about_paragraphs)
    assert "AI-generated" in about
    assert "not board" in about
    # and it must NOT claim the paper is all human-authored
    assert "All items are original, authored works" not in about


def test_a_paper_without_ai_content_is_unchanged(client):
    from app.export.obligations import Obligations

    o = Obligations()
    assert o.footer_attribution is None
    assert "AI" not in " ".join(o.about_paragraphs)


# ===========================================================================
# 7. End-to-end: an approved AI item on a real paper, in all three formats
# ===========================================================================


#: Seeds for the draw below. Fixed, not random: see the docstring.
AI_PROBE_SEED_BASE = 9000


def _paper_containing_an_ai_item(client, h, ai_codes: set[str], tries: int = 40) -> dict:
    """Generate papers until one of the approved AI items comes up.

    The generator draws at random, so this cannot be forced from outside without
    reaching into the database — and reaching in would mean the test is no longer
    exercising the same draw the app uses. Instead: flood one chapter's pool with
    approved AI items, then draw until one lands, and fail loudly if it never does.

    **The seeds are fixed, and that is a fix rather than a style choice.** This helper
    used to let the server pick a seed (`secrets.randbelow`), which made the whole test
    a coin flip: by the time this module runs, earlier modules have added ~10 authored
    chapter-3 MCQs to the 6 the seed provides, so the pool section A draws from is
    roughly 17-18 wide and holds only one or two AI items. Measured over seven
    full-suite runs, it failed twice. A test that fails one run in four is not
    protecting the disclosure guarantee — it is noise people learn to re-run.

    Fixed seeds make the same draw happen every time: once this passes it keeps
    passing, and a genuine regression still fails it. `tries` is generous because
    drawing 40 deterministic papers costs about two seconds and removes the last of
    the luck.
    """
    for attempt in range(tries):
        paper = client.post("/api/papers/generate", headers=h, json={
            "pattern_code": "PB-BISE-C9-PHY",
            "session_label": "AI disclosure probe",
            "school_name": "Demo School",
            "seed": AI_PROBE_SEED_BASE + attempt,
        })
        assert paper.status_code == 201, paper.text[:200]
        body = paper.json()
        used = {item["code"] for sec in body["sections"] for item in sec["items"]}
        if used & ai_codes:
            return body
    raise AssertionError(
        f"none of {sorted(ai_codes)} came up in {tries} seeded papers — the disclosure "
        f"path could not be exercised"
    )


def test_an_approved_ai_item_is_disclosed_in_every_export_format(client):
    """The paper must not look like a board paper. All three formats, same facts.

    This is the fourth provenance case, and it is the one where silence is most
    dangerous: an AI-drafted question printed on a school exam without saying so is
    a misrepresentation, not an oversight.
    """
    import io
    import zipfile

    from docx import Document
    import pymupdf

    h = _login(client)

    # Flood chapter 3 with approved AI items so a draw picks one.
    ai_codes: set[str] = set()
    for _ in range(4):
        body = generate(client, h, count=3).json()
        for draft in body["drafts"]:
            r = client.post(f"/api/ai/drafts/{draft['id']}/approve", headers=h)
            if r.status_code == 200:
                ai_codes.add(r.json()["code"])
    assert ai_codes, "no AI items were approved; cannot test disclosure"

    paper = _paper_containing_an_ai_item(client, h, ai_codes)
    paper_id = paper["id"]

    # --- PDF ---
    pdf = client.get(f"/api/papers/{paper_id}/pdf", headers=h).content
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        pages = [p.get_text() for p in doc]
    last = pages[-1]
    assert "AI-generated" in last, "PDF does not disclose the AI content"
    assert "not board" in last.lower(), "PDF does not say the items are not board questions"

    # --- DOCX ---
    docx_bytes = client.get(f"/api/papers/{paper_id}/docx", headers=h).content
    document = Document(io.BytesIO(docx_bytes))
    body_text = "\n".join(p.text for p in document.paragraphs)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                body_text += "\n" + cell.text
    footer = document.sections[0].footer.paragraphs[0].text
    assert "AI-generated" in body_text, "DOCX body does not disclose the AI content"
    assert "AI-generated" in footer, "DOCX footer does not disclose the AI content"

    # --- QTI ---
    qti = client.get(f"/api/papers/{paper_id}/qti", headers=h).content
    z = zipfile.ZipFile(io.BytesIO(qti))
    attribution = ""
    if "ATTRIBUTION.txt" in z.namelist():
        attribution = z.read("ATTRIBUTION.txt").decode("utf-8", "replace")
    manifest = z.read("imsmanifest.xml").decode("utf-8", "replace")
    assert "AI" in attribution or "AI" in manifest, (
        "the QTI package never mentions the AI content"
    )


def test_the_judge_refuses_to_silently_reuse_the_generator_model(monkeypatch):
    """An unset AI_JUDGE_MODEL must fail loudly, not quietly fall back.

    Falling back would leave the judge looking like it works while being the author
    marking its own homework — the failure R-44 exists to prevent, and invisible.
    """
    import app.ai.providers as pv
    from app.ai.base import ProviderError

    # These are bound at import time, so patch the module attributes rather than the
    # environment and reloading — a reload would not reach the already-bound names.
    monkeypatch.setattr(pv, "AI_PROVIDER", "openai")
    monkeypatch.setattr(pv, "AI_MODEL", "gpt-4o-mini")

    monkeypatch.setattr(pv, "AI_JUDGE_MODEL", "")
    with pytest.raises(ProviderError, match="AI_JUDGE_MODEL is not set"):
        pv.get_judge_provider()

    # naming it explicitly is allowed — the choice is then on the record
    monkeypatch.setattr(pv, "AI_JUDGE_MODEL", "gpt-4o")
    assert pv.get_judge_provider().info.model == "gpt-4o"
