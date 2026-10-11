"""MEGA-TURN #6 Part I browser check. Runs against the verification copy (never dev.db).
Signs in through localStorage the same way the app stores a session (rsp_token / rsp_user)."""
import json, sys, urllib.request
from playwright.sync_api import sync_playwright

API = "http://127.0.0.1:8000"
WEB = "http://127.0.0.1:3000"
OUT = "/home/user/docs/evidence/ui_mt6"


def login(email, password):
    req = urllib.request.Request(f"{API}/api/auth/login", data=json.dumps({"email": email, "password": password}).encode(),
                                 headers={"content-type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def session_init(login_body):
    user = login_body.get("teacher") or login_body.get("user") or login_body.get("super_admin") or {}
    return {"token": login_body["access_token"], "user": user}


results = {}
with sync_playwright() as p:
    browser = p.chromium.launch()

    def new_page(session):
        ctx = browser.new_context(viewport={"width": 1400, "height": 1000})
        ctx.add_init_script(
            "localStorage.setItem('rsp_token', %s); localStorage.setItem('rsp_user', %s);"
            % (json.dumps(session["token"]), json.dumps(json.dumps(session["user"])))
        )
        pg = ctx.new_page()
        pg.set_default_timeout(45000)
        return pg

    teacher = session_init(login("teacher@school.pk", "physics123"))
    pg = new_page(teacher)
    pg.goto(f"{WEB}/question-bank")
    pg.wait_for_selector("#class-f")
    pg.wait_for_function("() => document.body.innerText.includes('questions match') || document.body.innerText.includes('question match')")
    header = pg.locator("p.text-sm").first.inner_text()
    results["default_header"] = header.strip()
    results["class_options"] = pg.locator("#class-f option").all_inner_texts()
    results["subject_options_class9"] = pg.locator("#subject-f option").all_inner_texts()
    pg.screenshot(path=f"{OUT}/question-bank-class9-default.png", full_page=True)

    # Class 10: subjects change, and the count follows the class.
    pg.select_option("#class-f", "10")
    pg.wait_for_timeout(1500)
    results["subject_options_class10"] = pg.locator("#subject-f option").all_inner_texts()
    results["header_class10"] = pg.locator("p.text-sm").first.inner_text().strip()
    pg.screenshot(path=f"{OUT}/question-bank-class10.png", full_page=True)

    # Class 1: no rows in the bank. The selector must say so, not break.
    pg.select_option("#class-f", "1")
    pg.wait_for_timeout(1500)
    results["header_class1"] = pg.locator("p.text-sm").first.inner_text().strip()
    results["subject_options_class1"] = pg.locator("#subject-f option").all_inner_texts()

    # Back to Class 9 Physics, pick a chapter, then the topic list should narrow.
    pg.select_option("#class-f", "9")
    pg.wait_for_timeout(1200)
    pg.select_option("#subject-f", "Physics")
    pg.wait_for_timeout(1200)
    chapter_opts = pg.locator("#chapter option").all_inner_texts()
    results["chapter_options_count"] = len(chapter_opts)
    topic_all = pg.locator("#topic-f option").all_inner_texts()
    results["topic_options_all_count"] = len(topic_all)
    first_chapter = pg.locator("#chapter option").nth(1).get_attribute("value")
    pg.select_option("#chapter", first_chapter)
    pg.wait_for_timeout(1200)
    topic_in_chapter = pg.locator("#topic-f option").all_inner_texts()
    results["topic_options_in_chapter_count"] = len(topic_in_chapter)
    results["header_chapter"] = pg.locator("p.text-sm").first.inner_text().strip()
    if len(topic_in_chapter) > 1:
        pg.select_option("#topic-f", index=1)
        pg.wait_for_timeout(1500)
    results["header_with_topic"] = pg.locator("p.text-sm").first.inner_text().strip()
    results["topic_selected"] = pg.locator("#topic-f").input_value()
    pg.screenshot(path=f"{OUT}/question-bank-filters.png", full_page=True)

    # Saved searches and the bank pager stay on the same filters.
    results["pager_status"] = (pg.locator("[data-testid=bank-pager-status]").first.inner_text().strip()
                               if pg.locator("[data-testid=bank-pager-status]").count() else None)

    # Super admin review queue.
    sup = session_init(login("super@paperdesk.pk", "super123"))
    spg = new_page(sup)
    spg.goto(f"{WEB}/super/review")
    spg.wait_for_timeout(3000)
    results["super_review_text"] = spg.locator("main").first.inner_text()[:400] if spg.locator("main").count() else spg.inner_text("body")[:400]
    spg.screenshot(path=f"{OUT}/super-review.png", full_page=True)

    # Library search (teacher member).
    lpg = new_page(teacher)
    lpg.goto(f"{WEB}/library")
    lpg.wait_for_timeout(2500)
    box = lpg.locator("input[type=search], input[type=text]").first
    if box.count():
        box.fill("امتحان")
        box.press("Enter")
        lpg.wait_for_timeout(3000)
    results["library_text"] = lpg.inner_text("body")[:500]
    lpg.screenshot(path=f"{OUT}/library-search.png", full_page=True)
    browser.close()

json.dump(results, open(f"{OUT}/ui_check_results.json", "w"), ensure_ascii=False, indent=2)
print(json.dumps(results, ensure_ascii=False, indent=2)[:4000])
