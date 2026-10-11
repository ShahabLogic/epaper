"""QTI 2.1 export — the paper as an importable assessment package.

Target: IMS Question & Test Interoperability **2.1**, the version with the widest
practical support (Moodle 4.x "IMS QTI 2.1" import, Canvas, Blackboard, Sakai, and the
TAO/Open Assessment stack). QTI 3.0 is newer and better specified, but importing it is
not yet routine in the tools Pakistani schools and colleges actually run, so exporting
3.0 would produce files that look right and import nowhere.

What a package contains (a ZIP, `importable by Moodle out of the box`):

    imsmanifest.xml                     IMS Content Packaging manifest + LOM metadata
    assessment_test.xml                 the test: sections → item references
    items/<code>.xml                    one QTI assessmentItem per question
    ATTRIBUTION.txt                     the licence obligations, in the package itself

Two deliberate decisions:

1. **No question text is rewritten.** An item's stem goes into the package exactly as
   printed on the paper, options and marks included, so an imported quiz matches what
   the students saw on paper.
2. **The answer key travels, the model answer for written items travels with it.**
   Objective items carry `<correctResponse>` plus the standard `match_correct`
   response-processing template (so an LMS can auto-mark them). Written items carry the
   model answer as their correct response, which is a marking reference for the grader —
   QTI has no way to auto-mark prose, and pretending otherwise would hand schools a
   quiz that scores every written answer as wrong.
"""
from __future__ import annotations

import io
import zipfile
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from app.config import TIER_A_FOOTER_ATTRIBUTION
from app.export.obligations import REMOVED_NOTICE, item_removed, obligations_for

QTI_NS = "http://www.imsglobal.org/xsd/imsqti_v2p1"
QTI_XSD = "http://www.imsglobal.org/xsd/imsqti_v2p1.xsd"
CP_NS = "http://www.imsglobal.org/xsd/imscp_v1p1"
CP_XSD = "http://www.imsglobal.org/xsd/imscp_v1p1.xsd"
IMSMANIFEST_NS = "http://www.imsglobal.org/xsd/imsmd_v1p2"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"


def _xesc(text: str | None) -> str:
    """Escape for XML. `escape()` handles &, <, >; quotes matter inside attributes."""
    return escape(text or "", {'"': "&quot;", "'": "&apos;"})


def _item_identifier(paper, item) -> str:
    return f"{paper.code}-{item.question.code}".replace(" ", "_")


def _item_xml(paper, item, section_code: str) -> str:
    """One assessmentItem. MCQ → choiceInteraction; written → extendedTextInteraction.

    A purged item (Slice 2.5) becomes a **notice-only** item: no stem, no options, no
    correct response, nothing an LMS can score. It has to keep its slot — the test
    part references it by identifier — but the one thing it must not do is carry the
    withdrawn text into a system that will re-publish it.
    """
    q = item.question
    ident = _item_identifier(paper, item)

    if item_removed(item):
        return "".join([
            '<?xml version="1.0" encoding="UTF-8"?>',
            f'<assessmentItem xmlns="{QTI_NS}" xmlns:xsi="{XSI_NS}" '
            f'xsi:schemaLocation="{QTI_NS} {QTI_XSD}" identifier="{_xesc(ident)}" '
            f'title="{_xesc(REMOVED_NOTICE[:120])}" adaptive="false" '
            f'timeDependent="false" xml:lang="en">',
            "<itemBody>",
            f"<p>{_xesc(REMOVED_NOTICE)}</p>",
            "</itemBody>",
            "<itemmetadata><qtimetadata>",
            "<qtimetadatafield><fieldlabel>content_removed</fieldlabel>"
            "<fieldentry>true</fieldentry></qtimetadatafield>",
            "<qtimetadatafield><fieldlabel>section</fieldlabel>"
            f"<fieldentry>{_xesc(section_code)}</fieldentry></qtimetadatafield>",
            "<qtimetadatafield><fieldlabel>paper_code</fieldlabel>"
            f"<fieldentry>{_xesc(paper.code)}</fieldentry></qtimetadatafield>",
            "</qtimetadata></itemmetadata>",
            "</assessmentItem>",
        ])

    title = _xesc((q.stem_en or q.stem_ur or q.code)[:120])
    # Urdu-only items are printed as-is; QTI is language-neutral, so `xml:lang` marks it
    lang = "ur" if (q.language == "ur" and not q.stem_en) else "en"

    body_stem = q.stem_en or q.stem_ur or ""
    parts: list[str] = []
    parts.append(f'<?xml version="1.0" encoding="UTF-8"?>')
    parts.append(
        f'<assessmentItem xmlns="{QTI_NS}" xmlns:xsi="{XSI_NS}" '
        f'xsi:schemaLocation="{QTI_NS} {QTI_XSD}" '
        f'identifier="{_xesc(ident)}" title="{title}" adaptive="false" '
        f'timeDependent="false" xml:lang="{lang}">'
    )

    if q.options:
        # ---- objective item -------------------------------------------------
        correct = next((o for o in q.options if o.is_correct), None)
        parts.append(
            '<responseDeclaration identifier="RESPONSE" cardinality="single" '
            'baseType="identifier">'
        )
        if correct:
            parts.append(f'<correctResponse><value>{_xesc(correct.label)}</value>'
                         f'</correctResponse>')
        parts.append(("<mappingDefaultValue>0</mappingDefaultValue><mapping>"
                      + "".join(f'<mapEntry mapKey="{_xesc(o.label)}" '
                                f'mappedValue="{1 if o.is_correct else 0}"/>'
                                for o in q.options)
                      + "</mapping></responseDeclaration>"))
        parts.append('<outcomeDeclaration identifier="SCORE" cardinality="single" '
                     'baseType="float"><defaultValue><value>0</value></defaultValue>'
                     '</outcomeDeclaration>')
        parts.append('<itemBody>')
        if q.stem_en:
            parts.append(f"<p>{_xesc(q.stem_en)}</p>")
        if q.stem_ur and q.stem_ur != q.stem_en:
            parts.append(f'<p xml:lang="ur" dir="rtl">{_xesc(q.stem_ur)}</p>')
        parts.append('<choiceInteraction responseIdentifier="RESPONSE" shuffle="false" '
                     'maxChoices="1">')
        if body_stem:
            parts.append(f"<prompt>{_xesc(body_stem[:200])}</prompt>")
        for o in q.options:
            label = f"({o.label}) {o.text or ''}".strip()
            parts.append(f'<simpleChoice identifier="{_xesc(o.label)}" '
                         f'fixed="false">{_xesc(label)}</simpleChoice>')
        parts.append("</choiceInteraction></itemBody>")
        parts.append(f'<responseProcessing template="http://www.imsglobal.org/question/'
                     f'qti_v2p1/rptemplates/match_correct"/>')
    else:
        # ---- written item ----------------------------------------------------
        parts.append('<responseDeclaration identifier="RESPONSE" cardinality="single" '
                     f'baseType="string"><correctResponse><value>'
                     f'{_xesc((q.answer_en or "").strip())}</value></correctResponse>'
                     '</responseDeclaration>')
        parts.append('<outcomeDeclaration identifier="SCORE" cardinality="single" '
                     'baseType="float"><defaultValue><value>0</value></defaultValue>'
                     '</outcomeDeclaration>')
        parts.append("<itemBody>")
        if q.stem_en:
            parts.append(f"<p>{_xesc(q.stem_en)}</p>")
        if q.stem_ur and q.stem_ur != q.stem_en:
            parts.append(f'<p xml:lang="ur" dir="rtl">{_xesc(q.stem_ur)}</p>')
        parts.append('<extendedTextInteraction responseIdentifier="RESPONSE" '
                     'expectedLength="600"><prompt>Write your answer.</prompt>'
                     "</extendedTextInteraction></itemBody>")
        # No responseProcessing: an LMS must not auto-mark prose.

    parts.append(f"<itemmetadata><qtimetadata>"
                 f"<qtimetadatafield><fieldlabel>source_dataset</fieldlabel>"
                 f"<fieldentry>{_xesc(q.source_dataset)}</fieldentry></qtimetadatafield>"
                 f"<qtimetadatafield><fieldlabel>licence</fieldlabel>"
                 f"<fieldentry>{_xesc(q.license)}</fieldentry></qtimetadatafield>"
                 f"<qtimetadatafield><fieldlabel>attribution</fieldlabel>"
                 f"<fieldentry>{_xesc(q.attribution_text)}</fieldentry></qtimetadatafield>"
                 f"<qtimetadatafield><fieldlabel>section</fieldlabel>"
                 f"<fieldentry>{_xesc(section_code)}</fieldentry></qtimetadatafield>"
                 f"<qtimetadatafield><fieldlabel>tier</fieldlabel>"
                 f"<fieldentry>{_xesc(q.tier)}</fieldentry></qtimetadatafield>"
                 f"<qtimetadatafield><fieldlabel>paper_code</fieldlabel>"
                 f"<fieldentry>{_xesc(paper.code)}</fieldentry></qtimetadatafield>"
                 f"</qtimetadata></itemmetadata>")
    parts.append("</assessmentItem>")
    return "".join(parts)


def _assessment_test_xml(paper, item_files: dict[str, list[str]]) -> str:
    title = f"{paper.title_en}" + (f" — Variant {paper.variant_code}"
                                   if paper.variant_code else "")
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             f'<assessmentTest xmlns="{QTI_NS}" xmlns:xsi="{XSI_NS}" '
             f'xsi:schemaLocation="{QTI_NS} {QTI_XSD}" '
             f'identifier="{_xesc(paper.code)}" title="{_xesc(title)}">',
             '<outcomeDeclaration identifier="SCORE" cardinality="single" '
             'baseType="float"><defaultValue><value>0</value></defaultValue>'
             '</outcomeDeclaration>',
             f'<testPart identifier="part1" navigationMode="linear" '
             f'submissionMode="individual">',
             f'<itemSessionControl maxAttempts="0" showFeedback="false"/>']
    for sec in paper.sections:
        parts.append(f'<assessmentSection identifier="section-{_xesc(sec.code)}" '
                     f'title="{_xesc(f"Section {sec.code} — {sec.title_en}")}" '
                     f'visible="true">')
        for ident in item_files.get(sec.code, []):
            parts.append(f'<assessmentItemRef identifier="{_xesc(ident)}" '
                         f'href="items/{_xesc(ident)}.xml" '
                         f'category="{_xesc(sec.code)}"/>')
        parts.append("</assessmentSection>")
    parts += ["</testPart>", "</assessmentTest>"]
    return "".join(parts)


def _manifest_xml(paper, ob, resources: list[tuple[str, str]]) -> str:
    """IMS Content Packaging manifest; the licence record rides in the LOM metadata."""
    title = f"{paper.title_en}" + (f" — Variant {paper.variant_code}"
                                   if paper.variant_code else "")
    description = " | ".join(ob.about_paragraphs)
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             f'<manifest xmlns="{CP_NS}" xmlns:xsi="{XSI_NS}" '
             f'xsi:schemaLocation="{CP_NS} {CP_XSD}" identifier="paperdesk-'
             f'{_xesc(paper.code)}">',
             '<metadata>',
             f'<schema>PaperDesk QTI 2.1 package</schema>',
             f'<schemaversion>1.0</schemaversion>',
             f'<lom xmlns="{IMSMANIFEST_NS}"><general>'
             f'<title><string>{_xesc(title)}</string></title>'
             f'<description><string>{_xesc(description)}</string></description>'
             f'<keyword><string>PaperDesk</string></keyword>'
             f'<keyword><string>{_xesc(paper.school_name)}</string></keyword>'
             f'</general></lom>',
             '</metadata>',
             '<organizations>',
             f'<organization identifier="org-{_xesc(paper.code)}" structure="hierarchical">'
             f'<title>{_xesc(title)}</title>'
             f'<item identifier="item-{_xesc(paper.code)}" identifierref="res-test">'
             f'<title>{_xesc(title)}</title></item></organization>',
             '</organizations>',
             '<resources>',
             f'<resource identifier="res-test" type="imsqti_test_xmlv2p1" '
             f'href="assessment_test.xml">'
             f'<file href="assessment_test.xml"/>'
             f'<dependency identifierref="res-items"/>'
             f'<dependency identifierref="res-attribution"/>'
             '</resource>',
             '<resource identifier="res-items" type="imsqti_item_xmlv2p1">'
             + "".join(f'<file href="items/{_xesc(f)}"/>' for f, _ in resources)
             + '</resource>',
             '<resource identifier="res-attribution" type="webcontent" '
             'href="ATTRIBUTION.txt"><file href="ATTRIBUTION.txt"/></resource>',
             '</resources>',
             '</manifest>']
    return "".join(parts)


def _attribution_txt(paper, ob) -> str:
    lines = [
        f"PaperDesk — licence and source record",
        f"Paper: {paper.title_en} ({paper.code})"
        + (f" — Variant {paper.variant_code}" if paper.variant_code else ""),
        f"School: {paper.school_name}",
        f"Exported: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "Data sources used in this paper",
        "------------------------------",
    ]
    for s in ob.sources:
        lines.append(f"  {s.dataset} — {s.count} question(s)")
        if s.upstream:
            lines.append(f"    original examination source: {s.upstream}")
        lines.append(f"    licence: {s.license}" + (f" ({s.license_url})" if s.license_url else ""))
        if s.url:
            lines.append(f"    dataset: {s.url}")
    lines += ["", "Licence notes", "-------------"]
    lines += ob.about_paragraphs
    if ob.footer_attribution:
        lines += ["", "Footer attribution carried by the printed paper", "-" * 44,
                  ob.footer_attribution]
    # The disclosure lines come from the obligations module, not from here: they name
    # the dataset and its licence, and a second copy of those words would not have
    # noticed the fourth provenance case (R-41).
    lines += ["", *ob.summary_lines,
              "", TIER_A_FOOTER_ATTRIBUTION if ob.contains_tier_a else ""]
    return "\n".join(lines).rstrip() + "\n"


def render_paper_qti(paper) -> bytes:
    """Return a QTI 2.1 package (.zip) for a paper."""
    ob = obligations_for(paper)
    resources: list[tuple[str, str]] = []
    item_files: dict[str, list[str]] = {}
    items: list[tuple[str, str]] = []

    for sec in paper.sections:
        item_files[sec.code] = []
        for item in sorted(sec.items, key=lambda i: i.sort_order):
            ident = _item_identifier(paper, item)
            if ident in item_files[sec.code]:
                continue
            item_files[sec.code].append(ident)
            items.append((ident, _item_xml(paper, item, sec.code)))
            resources.append((f"{ident}.xml", ident))

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("imsmanifest.xml", _manifest_xml(paper, ob, resources))
        z.writestr("assessment_test.xml", _assessment_test_xml(paper, item_files))
        for ident, xml in items:
            z.writestr(f"items/{ident}.xml", xml)
        z.writestr("ATTRIBUTION.txt", _attribution_txt(paper, ob))
    return buf.getvalue()
