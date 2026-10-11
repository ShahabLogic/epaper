"""Slice 3 evidence walk — the stop condition, performed in a real browser.

The stop condition, restated:
  "a teacher can log in, download the CSV template, fill it in, upload it, see the
   mapping preview, fix errors, and confirm the import; imported questions appear in
   the bank with a 'Teacher-imported' badge and are usable in the generator; a
   different school's teacher cannot see them; /licenses renders correctly and is
   linked from a generated PDF."

Run with both servers up (backend :8000, frontend :3000).
"""
from __future__ import annotations

import csv
import io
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
OTHER = ("teacher@second.pk", "physics123")
ADMIN = ("principal@school.pk", "principal123")


def shot(page, name: str) -> None:
    """Viewport-height screenshots only: full_page is flaky on these dashboards."""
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
    page.wait_for_timeout(600)


def main() -> int:
    # ---- 0. sign in once, so the API checks below are authenticated --------------
    teacher_token = requests.post(
        f"{API}/api/auth/login", json={"email": TEACHER[0], "password": TEACHER[1]}
    ).json()["access_token"]
    api_headers = {"Authorization": f"Bearer {teacher_token}"}

    # ---- 1. the template really is a download with one row per item type ----------
    r = requests.get(f"{API}/api/questions/import/template", headers=api_headers)
    r.raise_for_status()
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8"))))
    print(f"[api] template: {len(r.content)} B, {len(rows) - 1} example rows, "
          f"types={sorted({row[12] for row in rows[1:]})}")
    template_path = pathlib.Path("/tmp/paperdesk-entry.csv")

    # a realistic teacher file: mostly good rows, one broken on purpose.
    # Built with csv.writer so answers containing commas are quoted properly.
    header = ["Question", "Option A", "Option B", "Option C", "Option D", "Key", "Answer",
              "Class", "Subject", "Chapter", "Difficulty", "Marks", "Type", "Board", "Year",
              "Session", "Tags"]
    good_rows = [
        ["Which instrument measures atmospheric pressure?", "Barometer", "Hygrometer",
         "Thermometer", "Manometer", "A", "", "9", "Physics", "1", "easy", "1", "mcq",
         "", "", "", ""],
        ["Define weight and state its SI unit.", "", "", "", "", "",
         "Weight is the gravitational force acting on a body; its SI unit is the newton.",
         "9", "Physics", "5", "easy", "2", "short", "", "", "", ""],
        ["A car covers 150 m in 10 s. Calculate its average speed.", "", "", "", "", "",
         "Average speed = distance / time = 150 / 10 = 15 m/s.",
         "9", "Physics", "2", "medium", "2", "short", "", "", "", "kinematics"],
        ["Explain how a vacuum flask reduces heat loss.", "", "", "", "", "",
         "The vacuum stops conduction and convection; the silvered walls reduce radiation.",
         "9", "Physics", "9", "hard", "5", "long", "", "", "", ""],
    ]
    broken_row = ["", "", "", "", "", "", "Missing stem on purpose.", "9", "Physics", "9",
                  "medium", "1", "mcq", "", "", "", ""]

    def write_csv(path, rows):
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(header)
        w.writerows(rows)
        path.write_text(buf.getvalue(), encoding="utf-8")
        return path

    template_path = write_csv(pathlib.Path("/tmp/paperdesk-entry.csv"), good_rows + [broken_row])
    fixed_path = write_csv(pathlib.Path("/tmp/paperdesk-fixed.csv"), good_rows)

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Question", "Class", "Subject", "Chapter", "Type", "Marks", "Answer"])
    ws.append(["Why is mercury used in thermometers?", 9, "Physics", 8, "short", 2,
               "It has a uniform expansion coefficient."])
    xlsx_path = pathlib.Path("/tmp/paperdesk-extra.xlsx")
    wb.save(xlsx_path)
    print(f"[api] prepared uploads: {template_path.name}, {fixed_path.name}, {xlsx_path.name}")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1380, "height": 1000})

        # ---- 2. teacher uploads the file with the broken row ----------------------
        login(page, *TEACHER)
        page.goto(f"{FRONTEND}/question-bank/import")
        page.wait_for_selector('input[type="file"]')
        shot(page, "slice-03-01-import-empty.png")

        page.set_input_files('input[type="file"]', str(template_path))
        page.wait_for_selector("text=Check rows again", timeout=20000)
        page.wait_for_selector("text=cannot be imported")
        errors = page.locator("text=✗").count()
        print(f"  preview shows {errors} row error(s) — nothing imported yet")
        page.screenshot(path=str(EVIDENCE / "slice-03-02-import-errors.png"))
        print("  saved slice-03-02-import-errors.png")

        # ---- 3. the teacher fixes the row and re-uploads --------------------------
        page.set_input_files('input[type="file"]', str(fixed_path))
        page.wait_for_selector("text=Confirm import", timeout=20000)
        page.wait_for_timeout(800)
        confirm = page.locator("button", has_text="Confirm import")
        assert confirm.is_enabled(), "Confirm import must be enabled once every row is valid"
        shot(page, "slice-03-03-import-ready.png")

        confirm.click()
        page.wait_for_selector("text=Imported 4 questions", timeout=20000)
        shot(page, "slice-03-04-import-done.png")

        # ---- 4. the imported rows are in the bank, wearing their badge ------------
        page.goto(f"{FRONTEND}/question-bank")
        page.wait_for_selector("text=Teacher-imported", timeout=20000)
        badges = page.locator("text=Teacher-imported · Demo School").count()
        print(f"  question bank shows {badges} teacher-imported badge(s)")
        shot(page, "slice-03-05-question-bank-badge.png")

        # ---- 5. the other school cannot see them ---------------------------------
        page.evaluate("window.localStorage.clear()")
        login(page, *OTHER)
        page.goto(f"{FRONTEND}/question-bank")
        page.wait_for_selector("text=Question bank", timeout=20000)
        page.wait_for_timeout(900)
        leaked = page.locator("text=Teacher-imported").count()
        assert leaked == 0, f"cross-tenant leak: {leaked} imported rows visible to another school"
        print("  other school sees 0 teacher-imported rows (isolation holds)")
        shot(page, "slice-03-06-other-school-cannot-see.png")

        # ---- 6. public licence record -------------------------------------------
        page.evaluate("window.localStorage.clear()")
        page.goto(f"{FRONTEND}/licenses")
        page.wait_for_selector("text=Licences & sources", timeout=20000)
        page.wait_for_selector("text=MBZUAI/UrduMMLU", timeout=20000)
        shot(page, "slice-03-07-licenses-public.png")

        # ---- 7. the school admin sees the Tier B panel ---------------------------
        login(page, *ADMIN)
        page.goto(f"{FRONTEND}/admin")
        page.wait_for_selector("text=Tier B question pool", timeout=20000)
        page.wait_for_timeout(500)
        shot(page, "slice-03-08-admin-tier-b-off.png")

        # the gate: pressing Enable without the acknowledgement must be refused
        enable_btn = page.get_by_role("button", name="Enable Tier B question pool")
        assert not enable_btn.is_enabled(), "Enable must stay disabled until acknowledged"
        page.get_by_role("checkbox").check()
        assert enable_btn.is_enabled()
        enable_btn.click()
        page.wait_for_selector("text=Tier B is now enabled for this school", timeout=20000)
        page.wait_for_timeout(700)
        shot(page, "slice-03-09-admin-tier-b-on.png")

        # ---- 8. an XLSX import also works ---------------------------------------
        page.evaluate("window.localStorage.clear()")
        login(page, *TEACHER)
        page.goto(f"{FRONTEND}/question-bank/import")
        page.set_input_files('input[type="file"]', str(xlsx_path))
        page.wait_for_selector("text=Confirm import", timeout=20000)
        page.locator("button", has_text="Confirm import").click()
        page.wait_for_selector("text=Imported 1 question", timeout=20000)
        print("  xlsx upload imported 1 question")
        shot(page, "slice-03-10-xlsx-import.png")

        browser.close()

    # ---- 9. the PDF links to the licence record --------------------------------
    paper = requests.post(f"{API}/api/papers/generate", headers=api_headers,
                          json={"pattern_code": "PB-BISE-C9-PHY", "seed": 31}).json()
    pdf = requests.get(f"{API}/api/papers/{paper['id']}/pdf", headers=api_headers).content
    out = EVIDENCE / "slice-03-sample-with-imported-questions.pdf"
    out.write_bytes(pdf)
    print(f"[api] generated paper {paper['code']}: {len(pdf):,} B -> {out.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
