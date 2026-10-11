"""Slice 6 evidence walk — generate, judge, review, approve, then print.

The stop condition, restated:

  "a teacher can generate question drafts from their own chapter text, see which ones
   the pipeline rejected and why, and approve the survivors — and nothing a model
   produced reaches a question bank or a printed paper until they do."

Run with both servers up and a freshly seeded DB:
    python3 scripts/evidence_slice6.py
"""
from __future__ import annotations

import pathlib
import sys

import requests

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _browser import sync_playwright  # sets LD_LIBRARY_PATH before Playwright loads

FRONTEND = "http://127.0.0.1:3000"
API = "http://127.0.0.1:8000"
EVIDENCE = pathlib.Path(__file__).resolve().parent.parent / "docs" / "evidence"
EVIDENCE.mkdir(parents=True, exist_ok=True)

TEACHER = ("teacher@school.pk", "physics123")

PASSAGE = (
    "Newton's second law of motion states that the acceleration of an object is directly "
    "proportional to the net force acting on it and inversely proportional to its mass. "
    "The relationship is written as force equals mass times acceleration, and the SI unit "
    "of force is the newton. A body of mass two kilograms accelerating at three metres "
    "per second squared experiences a net force of six newtons. Momentum is defined as "
    "the product of mass and velocity, and it is a vector quantity measured in kilogram "
    "metres per second. The law of conservation of momentum states that the total momentum "
    "of an isolated system remains constant provided no external force acts upon it. "
    "Friction is a force that opposes the relative motion of two surfaces in contact."
)


def shot(page, name: str) -> None:
    page.wait_for_timeout(350)
    path = EVIDENCE / name
    page.screenshot(path=str(path))
    print(f"  saved {name} ({path.stat().st_size:,} B)")


def element_shot(page, selector: str, name: str) -> None:
    page.wait_for_timeout(250)
    page.locator(selector).screenshot(path=str(EVIDENCE / name))
    print(f"  saved {name} ({(EVIDENCE / name).stat().st_size:,} B)")


def login(page, email: str, password: str) -> None:
    page.goto(f"{FRONTEND}/login")
    page.fill('input[type="email"]', email)
    page.fill('input[type="password"]', password)
    page.click('button[type="submit"]')
    page.wait_for_url(lambda url: "/login" not in url, timeout=15000)
    page.wait_for_timeout(700)


def main() -> int:
    token = requests.post(f"{API}/api/auth/login", json={
        "email": TEACHER[0], "password": TEACHER[1]}).json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}

    # ---- 0. the API story, with exact numbers --------------------------------
    prov = requests.get(f"{API}/api/ai/providers", headers=h).json()
    print(f"[api] provider={prov['provider']['provider']}:{prov['provider']['model']} "
          f"real_model={prov['is_real_model']} · judge={prov['judge']['model']}")

    bank_before = {q["code"] for q in requests.get(
        f"{API}/api/questions?class_level=9&subject=Physics&item_type=mcq",
        headers=h).json()}

    gen = requests.post(f"{API}/api/ai/generate", headers=h, json={
        "class_level": 9, "subject": "Physics", "chapter_no": 3, "item_type": "mcq",
        "count": 5, "source_kind": "text", "source_text": PASSAGE,
        "topic": "force momentum friction",
    }).json()
    g = gen["generation"]
    print(f"[api] requested {g['requested_count']} · produced {g['produced_count']} · "
          f"kept {g['kept_count']} · rejected {g['rejected_count']}")

    drafts = requests.get(f"{API}/api/ai/drafts", headers=h).json()
    draft_codes = {d["question"]["code"] for d in drafts}
    bank_after = {q["code"] for q in requests.get(
        f"{API}/api/questions?class_level=9&subject=Physics&item_type=mcq",
        headers=h).json()}
    print(f"[api] bank: {len(bank_before)} -> {len(bank_after)} · "
          f"drafts leaked into the bank: {sorted(draft_codes & bank_after) or 'NONE'}")

    # a paper drawn right now must not contain one
    paper = requests.post(f"{API}/api/papers/generate", headers=h, json={
        "pattern_code": "PB-BISE-C9-PHY", "session_label": "Slice 6 probe",
        "school_name": "Demo School"}).json()
    used = {i["code"] for s in paper["sections"] for i in s["items"]}
    print(f"[api] paper {paper['code']} · {len(used)} questions · "
          f"AI drafts on it: {sorted(draft_codes & used) or 'NONE'}")

    # ---- 1. the browser walk -------------------------------------------------
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 1100})
        login(page, *TEACHER)

        page.goto(f"{FRONTEND}/ai")
        page.wait_for_selector("[data-testid=provider-banner]", timeout=15000)
        page.wait_for_timeout(500)
        element_shot(page, "[data-testid=provider-banner]", "slice-06-01-provider-banner.png")
        shot(page, "slice-06-02-generate-form.png")

        # paste the sample passage and generate
        page.click("text=use the sample passage")
        page.wait_for_timeout(300)
        page.click("[data-testid=generate-btn]")
        page.wait_for_selector("[data-testid=run-report]", timeout=30000)
        page.wait_for_timeout(600)
        shot(page, "slice-06-03-run-report.png")
        element_shot(page, "[data-testid=run-report]", "slice-06-04-run-report-detail.png")

        # Approve everything, then run the SAME passage again. The pipeline must now
        # refuse to re-issue questions it already has — that is the dedupe gate, and it
        # is the one the teacher needs to see working rather than take on trust.
        for _ in range(page.locator("[data-testid=draft-row]").count()):
            row = page.locator("[data-testid=draft-row]").first
            if row.count() == 0:
                break
            row.locator("text=Approve").click()
            page.wait_for_timeout(400)
        print(f"  approved the first batch; queue now "
              f"{page.locator('[data-testid=draft-row]').count()}")

        page.click("[data-testid=generate-btn]")
        page.wait_for_selector("[data-testid=run-report]", timeout=30000)
        page.wait_for_timeout(600)
        rejections = requests.get(f"{API}/api/ai/generations", headers=h).json()[0]
        print(f"[api] second run on the same passage: kept {rejections['kept_count']}, "
              f"rejected {rejections['rejected_count']}")
        element_shot(page, "[data-testid=run-report]",
                     "slice-06-04b-rejections-with-reasons.png")

        # the approval queue
        page.locator("[data-testid=drafts]").scroll_into_view_if_needed()
        page.wait_for_timeout(400)
        element_shot(page, "[data-testid=drafts]", "slice-06-05-approval-queue.png")

        rows = page.locator("[data-testid=draft-row]")
        print(f"  drafts on screen after the second run: {rows.count()}")

        if rows.count():
            rows.first.locator("text=Approve").click()
            page.wait_for_selector("[data-testid=notice]", timeout=10000)
            page.wait_for_timeout(500)
            element_shot(page, "[data-testid=notice]", "slice-06-06-approved.png")
            shot(page, "slice-06-07-after-approval.png")
        else:
            print("  second run kept nothing — every item was a duplicate (see 04b)")

        # and reject the next
        remaining = page.locator("[data-testid=draft-row]")
        if remaining.count():
            remaining.first.locator("text=Discard").click()
            page.wait_for_timeout(600)
            element_shot(page, "[data-testid=notice]", "slice-06-08-discarded.png")

        browser.close()

    # ---- 2. prove the approved item is now in the bank and drawable ----------
    final_drafts = {d["question"]["code"]
                    for d in requests.get(f"{API}/api/ai/drafts", headers=h).json()}
    final_bank = {q["code"] for q in requests.get(
        f"{API}/api/questions?class_level=9&subject=Physics&item_type=mcq",
        headers=h).json()}
    print(f"[api] after review — bank {len(bank_before)} -> {len(final_bank)} · "
          f"drafts remaining {len(final_drafts)}")

    # ---- 3. a printed paper carrying an approved AI item says so -------------
    ai_codes = final_bank - bank_before
    print(f"[api] AI items now in the bank: {sorted(ai_codes)}")
    found = None
    for _ in range(12):
        p2 = requests.post(f"{API}/api/papers/generate", headers=h, json={
            "pattern_code": "PB-BISE-C9-PHY", "session_label": "AI disclosure",
            "school_name": "Demo School"}).json()
        used2 = {i["code"] for s in p2["sections"] for i in s["items"]}
        if used2 & ai_codes:
            found = p2
            break
    if found:
        pdf = requests.get(f"{API}/api/papers/{found['id']}/pdf", headers=h).content
        (EVIDENCE / "slice-06-paper-with-ai-item.pdf").write_bytes(pdf)
        import pymupdf
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            last = doc[-1].get_text()
        print(f"[api] paper {found['code']} contains an AI item · PDF discloses it: "
              f"{'AI-generated' in last} · says 'not board': {'not board' in last.lower()}"
              f" ({len(pdf):,} B)")
    else:
        print("[api] no paper drew an AI item in 12 tries (random draw) — "
              "disclosure is still covered by tests")

    print("\n[ok] Slice 6 walked end to end.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
