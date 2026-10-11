"""Slice 5 evidence walk — variants A–Z, the DOCX and the QTI package.

The stop condition, restated:
  "a teacher can give one paper a set of A–Z variants that differ in their questions,
   see which questions (if any) the variants still share, and take the paper out of the
   system as an editable DOCX and as a QTI 2.1 package that imports into an LMS —
   with the licence obligations intact in both."

Run with both servers up (backend :8000, frontend :3000) and a freshly seeded DB:
    rm -f backend/slice1.db && (cd backend && ./run.sh)   # in another terminal
    python3 scripts/evidence_slice5.py
"""
from __future__ import annotations

import io
import json
import pathlib
import sys
import zipfile
from xml.etree import ElementTree as ET

import requests

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _browser import sync_playwright  # sets LD_LIBRARY_PATH first

FRONTEND = "http://127.0.0.1:3000"
API = "http://127.0.0.1:8000"
EVIDENCE = pathlib.Path(__file__).resolve().parent.parent / "docs" / "evidence"
EVIDENCE.mkdir(parents=True, exist_ok=True)

TEACHER = ("teacher@school.pk", "physics123")
OTHER = ("teacher@second.pk", "physics123")


def shot(page, name: str) -> None:
    page.wait_for_timeout(350)
    path = EVIDENCE / name
    page.screenshot(path=str(path))
    print(f"  saved {name} ({path.stat().st_size:,} B)")


def login(page, email: str, password: str) -> None:
    page.goto(f"{FRONTEND}/login")
    page.fill('input[type="email"]', email)
    page.fill('input[type="password"]', password)
    page.click('button[type="submit"]')
    page.wait_for_url(lambda url: "/login" not in url, timeout=15000)
    page.wait_for_timeout(700)


def main() -> int:
    token = requests.post(f"{API}/api/auth/login",
                          json={"email": TEACHER[0], "password": TEACHER[1]}).json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    other = requests.post(f"{API}/api/auth/login",
                          json={"email": OTHER[0], "password": OTHER[1]}).json()["access_token"]
    h_other = {"Authorization": f"Bearer {other}"}

    # ---- 0. the API story first: exact numbers, not screenshots ----------------
    paper = requests.post(f"{API}/api/papers/generate", headers=h, json={
        "pattern_code": "PB-BISE-C9-PHY", "session_label": "1st Term Examination",
        "school_name": "Demo School",
    }).json()
    print(f"[api] generated {paper['code']} ({paper['total_marks']} marks, "
          f"{sum(len(s['items']) for s in paper['sections'])} questions)")

    fam = requests.post(f"{API}/api/papers/{paper['id']}/variants", headers=h,
                        json={"count": 3}).json()
    print(f"[api] family: base {fam['base']['variant_code']}, variants "
          f"{[v['variant_code'] for v in fam['variants']]} · disjoint={fam['fully_disjoint']}")
    for row in fam["overlap"]:
        print(f"[api]   {row['variant_code']}: {row['unique_count']}/{row['question_count']} "
              f"questions unique to it, {len(row['shared'])} shared")

    variant_b = next(v for v in fam["variants"] if v["variant_code"] == "B")

    # the letter has to be on the printed paper, or "variant" means nothing
    pdf = requests.get(f"{API}/api/papers/{variant_b['id']}/pdf", headers=h).content
    (EVIDENCE / "slice-05-variant-B.pdf").write_bytes(pdf)
    import pymupdf
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        cover = doc[0].get_text()
    print(f"[api] 'VARIANT B' printed on the cover: {'VARIANT B' in cover.upper()} "
          f"({len(pdf):,} B → slice-05-variant-B.pdf)")

    # ---- 1. DOCX ---------------------------------------------------------------
    docx_bytes = requests.get(f"{API}/api/papers/{variant_b['id']}/docx", headers=h).content
    (EVIDENCE / "slice-05-paper-B.docx").write_bytes(docx_bytes)
    from docx import Document
    doc = Document(io.BytesIO(docx_bytes))
    text = "\n".join(p.text for p in doc.paragraphs)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                text += "\n" + cell.text
    footer = doc.sections[0].footer.paragraphs[0].text
    print(f"[api] DOCX {len(docx_bytes):,} B · rows={len(doc.tables)} · "
          f"attribution={'UrduMMLU' in text} · /licenses={'/licenses' in text} · "
          f"footer={'Contains questions from UrduMMLU' in footer}")

    # ---- 2. QTI ----------------------------------------------------------------
    qti = requests.get(f"{API}/api/papers/{variant_b['id']}/qti", headers=h).content
    (EVIDENCE / "slice-05-paper-B.qti.zip").write_bytes(qti)
    z = zipfile.ZipFile(io.BytesIO(qti))
    for name in z.namelist():
        if name.endswith(".xml"):
            ET.fromstring(z.read(name))
    ns = {"q": "http://www.imsglobal.org/xsd/imsqti_v2p1"}
    test = ET.fromstring(z.read("assessment_test.xml"))
    refs = test.findall(".//q:assessmentItemRef", ns)
    print(f"[api] QTI {len(qti):,} B · {len(z.namelist())} entries · "
          f"{len(refs)} item references · XML all parses · "
          f"ATTRIBUTION.txt={'ATTRIBUTION.txt' in z.namelist()}")

    # ---- 3. isolation, checked not assumed -------------------------------------
    r = requests.get(f"{API}/api/papers/{variant_b['id']}/variants", headers=h_other)
    r2 = requests.get(f"{API}/api/papers/{variant_b['id']}/docx", headers=h_other)
    print(f"[api] other school: variants → {r.status_code}, docx → {r2.status_code} "
          f"(404 = invisible, never 403)")

    # ---- 4. the browser walk ---------------------------------------------------
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        login(page, *TEACHER)

        page.goto(f"{FRONTEND}/dashboard")
        page.wait_for_selector("text=Your papers", timeout=15000)
        shot(page, "slice-05-01-papers-list.png")

        page.goto(f"{FRONTEND}/paper/{paper['id']}")
        page.wait_for_selector("text=Variants A–Z", timeout=15000)
        page.wait_for_timeout(600)
        shot(page, "slice-05-02-variants-panel.png")

        page.wait_for_selector("text=These papers share questions", timeout=10000)
        # cropped to the warning itself: this is the honest-overlap evidence
        page.wait_for_timeout(300)
        warn = page.locator("[data-testid=variant-overlap]")
        warn.screenshot(path=str(EVIDENCE / "slice-05-03-overlap-warning.png"))
        print(f"  saved slice-05-03-overlap-warning.png "
              f"({(EVIDENCE / 'slice-05-03-overlap-warning.png').stat().st_size:,} B)")

        # draw two more from the panel, the way a teacher would
        page.select_option("#variant-count", "2")
        page.click("text=Generate variants")
        page.wait_for_selector("text=Added 2 variants", timeout=20000)
        page.wait_for_timeout(500)
        shot(page, "slice-05-04-after-generating.png")

        letters = page.eval_on_selector_all(
            "[data-testid=variant-chips] a",
            "els => els.map(e => e.textContent.trim())",
        )
        print(f"  chips on the page: {letters}")

        # open a variant from the chip row: the letter must be on the paper page too
        page.click(f"a[href='/paper/{variant_b['id']}']")
        page.wait_for_selector("text=VARIANT B", timeout=15000)
        page.wait_for_timeout(500)
        shot(page, "slice-05-05-variant-page.png")

        # the two exports are offered where the teacher looks for them
        for label in ("⬇ DOCX", "⬇ QTI", "⬇ Download PDF"):
            assert page.locator(f"text={label}").count() > 0, label
        print("  DOCX / QTI / PDF download buttons all present")

        # cropped to the header: the three export buttons, on a variant page
        page.wait_for_timeout(400)
        page.locator("[data-testid=variant-panel]").screenshot(
            path=str(EVIDENCE / "slice-05-06-panel-from-a-variant.png"))
        print(f"  saved slice-05-06-panel-from-a-variant.png "
              f"({(EVIDENCE / 'slice-05-06-panel-from-a-variant.png').stat().st_size:,} B)")

        browser.close()

    print("\n[ok] Slice 5 walked end to end.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
