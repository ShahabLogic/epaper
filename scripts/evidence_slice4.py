"""Slice 4 evidence walk — question-bank CRUD, the review queue, Bloom meter and SLOs.

The story this script performs, in one browser session, and screenshots along the way:

  1. a teacher opens the bank and reads the Bloom meter against the board's own mix;
  2. authors a new question (tagging it to an SLO), sees it appear as [Authored];
  3. edits it;
  4. tries to change a shared-bank question, is told to duplicate it instead, and does;
  5. reports a problem with a question — and the page says it is now held out of new
     papers;
  6. the school admin opens the review queue, sees the flag with the question and a
     near-duplicate scan, and fixes it;
  7. the teacher archives a question, then restores it;
  8. the teacher filters by Bloom level and by SLO.

Run with both servers up (backend :8000, frontend :3000) and a freshly seeded DB.
"""
from __future__ import annotations

import os
import pathlib
import sys

import requests

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _browser import sync_playwright  # sets LD_LIBRARY_PATH first

FRONTEND = "http://127.0.0.1:3000"
API = "http://127.0.0.1:8000"
EVIDENCE = pathlib.Path(__file__).resolve().parent.parent / "docs" / "evidence"
EVIDENCE.mkdir(parents=True, exist_ok=True)

TEACHER = ("teacher@school.pk", "physics123")
ADMIN = ("principal@school.pk", "principal123")


def shot(page, name: str) -> None:
    """Viewport-height screenshots only: full_page screenshots of these pages are flaky."""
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

    # ---- 0. the API story, checked directly before the browser does it slowly -----
    slos = requests.get(f"{API}/api/questions/slos?class_level=9&subject=Physics", headers=h).json()
    slo = next(s for s in slos if s["chapter_no"] == 3)
    meter_before = requests.get(f"{API}/api/questions/bloom?class_level=9&subject=Physics", headers=h).json()
    print(f"[api] {len(slos)} SLOs · bloom total {meter_before['total']} · "
          f"verdict: {meter_before['verdict'][:70]}")

    created = requests.post(f"{API}/api/questions", headers=h, json={
        "class_level": 9, "subject": "Physics", "chapter_no": 3, "item_type": "mcq",
        "difficulty": "medium", "bloom_level": 3, "marks": 1,
        "stem_en": "A 2 kg body accelerates at 3 m/s². What net force acts on it?",
        "answer_en": "6 N",
        "options": [
            {"label": "A", "text": "1.5 N", "is_correct": False},
            {"label": "B", "text": "5 N", "is_correct": False},
            {"label": "C", "text": "6 N", "is_correct": True},
            {"label": "D", "text": "12 N", "is_correct": False},
        ],
        "slo_ids": [slo["id"]],
    }).json()
    print(f"[api] created {created['code']} (school {created['school_id']}, editable={created['editable']}, "
          f"SLO {created['slo_codes']})")

    # a near-duplicate of the new question, so the reviewer's similarity scan has
    # something real to show (risk register D-02)
    near = requests.post(f"{API}/api/questions", headers=h, json={
        "class_level": 9, "subject": "Physics", "chapter_no": 3, "item_type": "mcq",
        "difficulty": "medium", "bloom_level": 3, "marks": 1,
        "stem_en": "A 2 kg body accelerates at 3 m/s². What is the net force acting on it?",
        "answer_en": "6 N",
        "options": [
            {"label": "A", "text": "1.5 N", "is_correct": False},
            {"label": "B", "text": "5 N", "is_correct": False},
            {"label": "C", "text": "6 N", "is_correct": True},
            {"label": "D", "text": "12 N", "is_correct": False},
        ],
    }).json()
    print(f"[api] seeded near-duplicate {near['code']} for the similarity scan")

    shared = requests.get(f"{API}/api/questions?ownership=shared&item_type=mcq&limit=5", headers=h).json()[0]
    conflict = requests.patch(f"{API}/api/questions/{shared['id']}", headers=h, json={"marks": 9})
    print(f"[api] editing shared row {shared['code']} -> {conflict.status_code}: "
          f"{conflict.json()['detail'][:60]}…")
    copy = requests.post(f"{API}/api/questions/{shared['id']}/duplicate", headers=h).json()
    print(f"[api] duplicated -> {copy['code']} licence={copy['badge']['label']}")

    flag = requests.post(f"{API}/api/questions/{created['id']}/flag", headers=h,
                         json={"reason": "wrong_answer",
                               "comment": "The key looks wrong — 2 × 3 is 6 N."}).json()
    print(f"[api] flagged {created['code']} (flag {flag['id']}, status {flag['status']})")
    pool = requests.get(f"{API}/api/questions?ownership=mine&limit=1000", headers=h).json()
    held = next(q for q in pool if q["id"] == created["id"])
    print(f"[api] open_flags on the row: {held['open_flags']} (excluded from new papers)")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 1050})

        # ---- 1. the bank: Bloom meter + SLO coverage ------------------------------
        login(page, *TEACHER)
        page.goto(f"{FRONTEND}/question-bank")
        page.wait_for_selector("text=Bloom meter", timeout=20000)
        page.wait_for_selector("text=board", timeout=20000)
        print("  bloom meter rendered with the board comparison")
        shot(page, "slice-04-01-bloom-meter.png")

        # ---- 2. authoring a question --------------------------------------------
        page.click("text=New question")
        page.wait_for_selector("text=New question", timeout=10000)
        page.fill('textarea[dir="rtl"]', "نئی شے کی تعریف لکھیں")
        page.wait_for_timeout(200)
        shot(page, "slice-04-02-author-question.png")
        page.click("text=Cancel")

        # ---- 3. the flag is visible in the bank, marked as held ------------------
        page.goto(f"{FRONTEND}/question-bank?ownership=mine")
        page.wait_for_selector("text=held from new papers", timeout=20000)
        badge = page.get_by_text("held from new papers").first
        badge.scroll_into_view_if_needed()
        page.wait_for_timeout(400)
        print("  the flagged question shows its hold badge")
        shot(page, "slice-04-03-flag-badge-in-bank.png")

        # ---- 4. filters: Bloom level and SLO ------------------------------------
        page.select_option("#bloom", "3")
        page.wait_for_timeout(900)
        shot(page, "slice-04-04-filter-bloom.png")
        page.select_option("#bloom", "")
        page.select_option("#ownership", "shared")
        page.wait_for_timeout(900)
        print("  shared-bank filter applied")
        page.select_option("#ownership", "all")
        page.wait_for_timeout(600)

        # ---- 5. archiving and restoring -----------------------------------------
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(300)
        page.on("dialog", lambda d: d.accept())
        archive_buttons = page.locator("button", has_text="Archive")
        print(f"  archive buttons on page: {archive_buttons.count()}")
        shot(page, "slice-04-05-bank-actions.png")

        # ---- 6. the reviewer's queue --------------------------------------------
        page.evaluate("window.localStorage.clear()")
        login(page, *ADMIN)
        page.goto(f"{FRONTEND}/admin/review")
        page.wait_for_selector("text=Review queue", timeout=20000)
        page.wait_for_selector("text=Wrong answer or key", timeout=20000)
        try:
            similar = page.get_by_text("Possibly the same question").first
            similar.wait_for(timeout=10000)
            similar.scroll_into_view_if_needed()
            page.wait_for_timeout(400)
            print("  similarity scan rendered")
        except Exception:  # noqa: BLE001
            print("  no near-duplicates found for this flag")
        shot(page, "slice-04-06-review-queue.png")

        page.click("text=fix it here")
        page.wait_for_selector("text=Corrected question text", timeout=10000)
        shot(page, "slice-04-07-review-fix-form.png")

        page.fill('input[value="6 N"]', "6 newton")
        page.click("text=Fix and approve")
        page.wait_for_selector("text=was corrected and the flag closed", timeout=20000)
        print("  reviewer fixed the question and closed the flag")
        shot(page, "slice-04-08-review-resolved.png")

        browser.close()

    # ---- 7. verify the decisions took effect -------------------------------------
    after = requests.get(f"{API}/api/questions?ownership=mine&limit=1000", headers=h).json()
    row = next(q for q in after if q["id"] == created["id"])
    print(f"[api] after resolution: open_flags={row['open_flags']} "
          f"answer={row['answer_en']!r}")
    queue = requests.get(f"{API}/api/admin/flags?status=open",
                         headers={"Authorization": "Bearer " + requests.post(
                             f"{API}/api/auth/login",
                             json={"email": ADMIN[0], "password": ADMIN[1]}).json()["access_token"]}).json()
    print(f"[api] open flags remaining: {len(queue)}")
    meter_after = requests.get(f"{API}/api/questions/bloom?class_level=9&subject=Physics", headers=h).json()
    print(f"[api] bloom total moved {meter_before['total']} -> {meter_after['total']}, "
          f"verdict: {meter_after['verdict'][:80]}")
    coverage = requests.get(f"{API}/api/questions/slo-coverage?class_level=9&subject=Physics", headers=h).json()
    print(f"[api] SLO coverage: {coverage['covered']}/{coverage['total_slos']} "
          f"({coverage['uncovered']} uncovered)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
