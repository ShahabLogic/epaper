"""Slice 5 — DOCX and QTI 2.1 export.

The rule these tests defend: **a new export format must not become a new place for the
licence obligations to leak.** Slice 3 pinned the footer, the source table, the Tier B
state and the `/licenses` link onto the PDF. The DOCX and the QTI package are now held
to the same standard, from the same source (`app.export.obligations`), so a reviewer can
check three artefacts and find one set of facts.

Also pinned here:
* the answer key in an export matches the paper it came from (the worst possible bug);
* the key is absent when the teacher turned it off;
* exports are tenant-scoped like everything else — 404, never 403, across schools;
* the QTI package is a valid ZIP whose XML parses, with one item per question and the
  right answer per item;
* an objective item is auto-markable, a written item is *not* (QTI must not let an LMS
  score prose).
"""
import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if "app.database" not in sys.modules:
    _tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"

import pytest  # noqa: E402
from docx import Document  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import (  # noqa: E402
    OTHER_TEACHER_EMAIL,
    OTHER_TEACHER_PASSWORD,
    STUDENT_EMAIL,
    STUDENT_PASSWORD,
    TEACHER_EMAIL,
    TEACHER_PASSWORD,
)
from app.main import app  # noqa: E402

PATTERN = "PB-BISE-C9-PHY"
QTI_NS = {"q": "http://www.imsglobal.org/xsd/imsqti_v2p1"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="module")
def teacher(client):
    return _login(client, TEACHER_EMAIL, TEACHER_PASSWORD)


@pytest.fixture(scope="module")
def other_teacher(client):
    return _login(client, OTHER_TEACHER_EMAIL, OTHER_TEACHER_PASSWORD)


@pytest.fixture(scope="module")
def student(client):
    return _login(client, STUDENT_EMAIL, STUDENT_PASSWORD)


@pytest.fixture(scope="module")
def paper(client, teacher):
    r = client.post("/api/papers/generate", headers=teacher,
                    json={"pattern_code": PATTERN, "session_label": "1st Term Examination",
                          "school_name": "Demo School"})
    assert r.status_code == 201, r.text
    return r.json()


def _docx_text(data: bytes) -> str:
    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.extend(p.text for p in cell.paragraphs)
    for section in doc.sections:
        parts.extend(p.text for p in section.footer.paragraphs)
    return "\n".join(parts)


# --------------------------------------------------------------------------- DOCX
def test_docx_is_a_real_word_document(client, teacher, paper):
    r = client.get(f"/api/papers/{paper['id']}/docx", headers=teacher)
    assert r.status_code == 200
    assert r.content[:2] == b"PK", "a .docx is an OOXML zip"
    assert "wordprocessingml" in r.headers["content-type"]
    assert ".docx" in r.headers["content-disposition"]
    Document(io.BytesIO(r.content))          # opens without repair


def test_docx_carries_every_licence_obligation(client, teacher, paper):
    """The obligations Slice 3 pinned to the PDF, now pinned to the DOCX too."""
    data = client.get(f"/api/papers/{paper['id']}/docx", headers=teacher).content
    text = _docx_text(data)
    assert "UrduMMLU" in text, "the dataset must be named"
    assert "CC-BY-4.0" in text, "the licence must be named"
    assert "/licenses" in text, "the public licence record must be linked"
    assert "Contains questions from UrduMMLU (CC-BY-4.0)" in text, \
        "the footer attribution string must appear verbatim"
    assert "About This Paper" in text
    assert "Tier B pools (third-party sources) are" in text, \
        "the pool's state is printed even when the paper uses none of it"


def test_docx_prints_the_variant_letter(client, teacher, paper):
    fam = client.post(f"/api/papers/{paper['id']}/variants", headers=teacher,
                      json={"count": 1}).json()
    variant_b = next(v for v in fam["variants"] if v["variant_code"] == "B")
    text = _docx_text(client.get(f"/api/papers/{variant_b['id']}/docx",
                                 headers=teacher).content)
    assert "VARIANT B" in text
    assert variant_b["code"] in text, "the paper code identifies which file this is"


def test_docx_contains_both_languages(client, teacher, paper):
    text = _docx_text(client.get(f"/api/papers/{paper['id']}/docx", headers=teacher).content)
    assert any("\u0600" <= ch <= "\u06ff" for ch in text), "Urdu stems must survive"
    assert "SECTION A" in text and "SECTION B" in text and "SECTION C" in text


def test_docx_answer_key_belongs_to_this_paper(client, teacher, paper):
    """Spot-check the key against the API's own view of the paper."""
    text = _docx_text(client.get(f"/api/papers/{paper['id']}/docx", headers=teacher).content)
    assert "ANSWER KEY" in text
    for section in paper["sections"]:
        for item in section["items"][:2]:
            if item["options"]:
                correct = next(o for o in item["options"] if o["is_correct"])
                assert f"({correct['label']}) {correct['text']}" in text, item["code"]


def test_docx_omits_the_key_when_the_teacher_says_so(client, teacher):
    r = client.post("/api/papers/generate", headers=teacher,
                    json={"pattern_code": PATTERN, "show_answer_key": False,
                          "session_label": "No key"})
    assert r.status_code == 201, r.text
    text = _docx_text(client.get(f"/api/papers/{r.json()['id']}/docx",
                                 headers=teacher).content)
    assert "ANSWER KEY" not in text.upper(), \
        "the key must be absent when show_answer_key is False"
    assert "About This Paper" in text, "the licence record is printed either way"


# --------------------------------------------------------------------------- QTI
def _qti(client, headers, paper_id) -> zipfile.ZipFile:
    r = client.get(f"/api/papers/{paper_id}/qti", headers=headers)
    assert r.status_code == 200, r.text
    assert r.content[:2] == b"PK"
    assert "zip" in r.headers["content-type"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert z.testzip() is None, "the package must not be corrupt"
    return z


def test_qti_package_is_well_formed(client, teacher, paper):
    z = _qti(client, teacher, paper["id"])
    names = z.namelist()
    for required in ("imsmanifest.xml", "assessment_test.xml", "ATTRIBUTION.txt"):
        assert required in names, f"{required} missing from the package"
    for name in names:
        if name.endswith(".xml"):
            ET.fromstring(z.read(name))          # raises on malformed XML
    root = ET.fromstring(z.read("assessment_test.xml"))
    assert root.tag.endswith("assessmentTest")
    refs = root.findall(".//q:assessmentItemRef", QTI_NS)
    total = sum(len(s["items"]) for s in paper["sections"])
    assert len(refs) == total, "one item reference per question"


def test_qti_has_one_item_file_per_question_with_its_own_answer(client, teacher, paper):
    z = _qti(client, teacher, paper["id"])
    item_files = [n for n in z.namelist() if n.startswith("items/")]
    total = sum(len(s["items"]) for s in paper["sections"])
    assert len(item_files) == total

    # the identifier carries the paper code, so a package can always be traced back
    assert all(paper["code"] in n for n in item_files)

    # check three MCQs against the paper's own key
    checked = 0
    for section in paper["sections"]:
        for item in section["items"]:
            if not item["options"] or checked >= 3:
                continue
            ident = f"{paper['code']}-{item['code']}".replace(" ", "_")
            xml = ET.fromstring(z.read(f"items/{ident}.xml"))
            correct = item and next(o for o in item["options"] if o["is_correct"])
            value = xml.find(".//q:correctResponse/q:value", QTI_NS)
            assert value is not None, f"{ident} carries no correct response"
            assert value.text == correct["label"], ident
            choices = xml.findall(".//q:simpleChoice", QTI_NS)
            assert len(choices) == len(item["options"])
            checked += 1
    assert checked == 3


def test_qti_marks_objective_items_markable_and_written_items_not(client, teacher, paper):
    """A quiz that auto-marks prose is worse than no quiz: every written answer would
    score zero. Objective items get `match_correct`; written items get no processing."""
    z = _qti(client, teacher, paper["id"])
    mcq_items = [n for n in z.namelist() if n.startswith("items/")]
    saw_objective = saw_written = False
    for name in mcq_items:
        xml = ET.fromstring(z.read(name))
        interaction = xml.find(".//q:choiceInteraction", QTI_NS)
        processing = xml.find("q:responseProcessing", QTI_NS)
        text_interaction = xml.find(".//q:extendedTextInteraction", QTI_NS)
        if interaction is not None:
            saw_objective = True
            assert processing is not None, f"{name} has no response processing"
            assert interaction.get("maxChoices") == "1"
            assert interaction.get("shuffle") == "false", \
                "shuffling options would break the printed answer key's lettering"
        if text_interaction is not None:
            saw_written = True
            assert processing is None, f"{name} must not be auto-marked"
            assert xml.find(".//q:correctResponse/q:value", QTI_NS) is not None, \
                "the model answer is the grader's reference"
    assert saw_objective and saw_written


def test_qti_and_docx_carry_the_attribution_into_the_package(client, teacher, paper):
    z = _qti(client, teacher, paper["id"])
    attribution = z.read("ATTRIBUTION.txt").decode()
    assert "UrduMMLU" in attribution
    assert "/licenses" in attribution
    assert "CC-BY-4.0" in attribution
    assert "Tier B" in attribution, "the pool's state travels with the package too"

    manifest = z.read("imsmanifest.xml").decode()
    assert "UrduMMLU" in manifest, "the LOM description names the dataset"
    assert "/licenses" in manifest

    # every item records where it came from, so a distributed package stays auditable
    first = next(n for n in z.namelist() if n.startswith("items/"))
    item_xml = z.read(first).decode()
    assert "qtimetadata" in item_xml
    assert "attribution" in item_xml


def test_qti_records_the_variant(client, teacher, paper):
    fam = client.post(f"/api/papers/{paper['id']}/variants", headers=teacher,
                      json={"count": 1}).json()
    variant_b = next(v for v in fam["variants"] if v["variant_code"] == "B")
    z = _qti(client, teacher, variant_b["id"])
    manifest = z.read("imsmanifest.xml").decode()
    assert "Variant B" in manifest


# --------------------------------------------------------------------------- guards
def test_exports_are_tenant_scoped(client, other_teacher, teacher, paper):
    for fmt in ("pdf", "docx", "qti"):
        assert client.get(f"/api/papers/{paper['id']}/{fmt}",
                          headers=other_teacher).status_code == 404, fmt


def test_students_cannot_export(client, student, paper):
    for fmt in ("docx", "qti"):
        assert client.get(f"/api/papers/{paper['id']}/{fmt}",
                          headers=student).status_code == 403, fmt


def test_exports_require_a_token(client, paper):
    for fmt in ("docx", "qti"):
        assert client.get(f"/api/papers/{paper['id']}/{fmt}").status_code == 401, fmt


def test_an_unknown_paper_is_404(client, teacher):
    for fmt in ("docx", "qti"):
        assert client.get(f"/api/papers/999999/{fmt}", headers=teacher).status_code == 404
