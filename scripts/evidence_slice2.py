"""Walk the whole Slice 2 flow through the real UI and capture evidence.

Run:  python3 scripts/evidence_slice2.py
Requires both dev servers up (backend :8000, frontend :3000) and playwright chromium.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _browser import sync_playwright  # sets LD_LIBRARY_PATH first

BASE = os.environ.get("APP_URL", "http://127.0.0.1:3000")
EVID = Path(__file__).resolve().parent.parent / "docs" / "evidence"
EVID.mkdir(parents=True, exist_ok=True)

SCHOOL = "Govt. High School Attock"
SLUG = "ghs-attock"
ADMIN_EMAIL = "principal@ghs-attock.pk"
ADMIN_PW = "attockpass123"
TEACHER_EMAIL = "physicsteacher@ghs-attock.pk"
TEACHER_PW = "attockteach123"


def shot(page, name):
    """Viewport-height shots: full-page captures of these long dashboards are both
    unreadable at review size and unreliable in headless chromium."""
    path = EVID / name
    page.screenshot(path=str(path), full_page=False)
    print(f"  → {path.relative_to(EVID.parent.parent)}  ({path.stat().st_size:,} B)")


def sign_out(page):
    page.click("button:has-text('Sign out')")
    page.wait_for_url("**/login")


def login(page, email, password):
    page.goto(f"{BASE}/login")
    page.fill("#email", email)
    page.fill("#password", password)
    page.click("button[type=submit]")
    page.wait_for_url(lambda url: "/login" not in url, timeout=15000)


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 1000})

        # ---------------------------------------------------------- 1. login
        page.goto(f"{BASE}/login")
        page.wait_for_selector("text=Demo accounts")
        shot(page, "slice-02-01-login-four-roles.png")

        # ------------------------------------------------- 2. SuperAdmin view
        login(page, "super@paperdesk.pk", "super123")
        page.wait_for_selector("text=Platform administration")
        page.wait_for_selector("text=Create a school")
        shot(page, "slice-02-02-super-overview.png")

        page.fill("#school-name", SCHOOL)
        page.fill("#admin-email", ADMIN_EMAIL)
        page.click("button:has-text('Create school')")
        page.wait_for_selector("text=Copy link", timeout=15000)
        invite_url = page.locator("code").first.inner_text().strip()
        print(f"  admin invite: {invite_url}")
        shot(page, "slice-02-03-super-created-school-invite.png")
        sign_out(page)

        # ------------------------------------- 3. SchoolAdmin accepts invite
        page.goto(invite_url)
        page.wait_for_selector("text=Set up your account")
        page.wait_for_selector("text=You have been invited")
        shot(page, "slice-02-04-invite-accept-page.png")
        page.fill("#name", "Attock Principal")
        page.fill("#pw", ADMIN_PW)
        page.fill("#pw2", ADMIN_PW)
        page.click("button:has-text('Create account')")
        page.wait_for_url("**/login", timeout=15000)

        login(page, ADMIN_EMAIL, ADMIN_PW)
        page.wait_for_selector("text=School administration")
        shot(page, "slice-02-05-new-school-admin-empty.png")

        # ------------------------------------- 4. SchoolAdmin invites a teacher
        page.fill("#invite-email", TEACHER_EMAIL)
        page.click("button:has-text('Create invitation')")
        page.wait_for_selector("text=Sign-up link for", timeout=15000)
        teacher_url = page.locator("code").first.inner_text().strip()
        print(f"  teacher invite: {teacher_url}")
        shot(page, "slice-02-06-admin-invite-once-only.png")

        # statuses + audit trail (dismiss the one-time panel first so the table is clear)
        page.click("button:has-text('Dismiss')")
        page.wait_for_selector("text=pending")
        shot(page, "slice-02-07-admin-invitation-status-and-audit.png")
        sign_out(page)

        # ------------------------------------- 5. Teacher accepts and generates
        page.goto(teacher_url)
        page.wait_for_selector("text=Set up your account")
        page.fill("#name", "Attock Physics Teacher")
        page.fill("#pw", TEACHER_PW)
        page.fill("#pw2", TEACHER_PW)
        page.click("button:has-text('Create account')")
        page.wait_for_url("**/login", timeout=15000)

        login(page, TEACHER_EMAIL, TEACHER_PW)
        page.wait_for_selector("text=Generate a paper")
        page.wait_for_selector("text=Basis:")
        shot(page, "slice-02-08-teacher-pattern-basis.png")

        page.fill("#school", SCHOOL)
        page.fill("#session", "1st Term Examination")
        page.click("button:has-text('Generate paper')")
        page.wait_for_url("**/paper/**", timeout=30000)
        page.wait_for_selector("text=1st Term Examination", timeout=15000)
        shot(page, "slice-02-09-teacher-paper-preview.png")

        # ------------------------------------- 6. the other school is unaffected
        page.evaluate("localStorage.clear()")
        page.goto(f"{BASE}/login")
        login(page, "teacher@school.pk", "physics123")
        page.wait_for_selector("text=Generate a paper")
        # Demo School's teacher has a real bank and its own papers (see Slice 1);
        # the Attock teacher's paper is invisible here. Capture the bank as the
        # visible proof that each teacher sees their own school's world.
        page.goto(f"{BASE}/question-bank")
        page.wait_for_selector("text=Question Bank")
        page.wait_for_selector("text=Chapter")
        shot(page, "slice-02-10-demo-school-teacher-own-scope.png")

        browser.close()

    print("\nSlice 2 evidence written to docs/evidence/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
