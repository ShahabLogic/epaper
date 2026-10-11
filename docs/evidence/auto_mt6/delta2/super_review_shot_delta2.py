"""MEGA-TURN 6 autonomous Phase 7: /super/review screenshot after migration 0019.
Runs against the scratch copy (API 8001, a copy of dev.db after 0019). Never dev.db."""
import json, urllib.request
from playwright.sync_api import sync_playwright

API = "http://127.0.0.1:8001"
WEB = "http://127.0.0.1:3000"
OUT = "/home/user/docs/evidence/auto_mt6"

def login(email, password):
    req = urllib.request.Request(f"{API}/api/auth/login",
        data=json.dumps({"email": email, "password": password}).encode(),
        headers={"content-type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))

body = login("super@paperdesk.pk", "super123")
user = body.get("teacher") or body.get("user") or body.get("super_admin") or {}
result = {}
with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width": 1400, "height": 1000})
    ctx.add_init_script("localStorage.setItem('rsp_token', %s); localStorage.setItem('rsp_user', %s);"
                        % (json.dumps(body["access_token"]), json.dumps(json.dumps(user))))
    pg = ctx.new_page()
    pg.set_default_timeout(60000)
    pg.goto(f"{WEB}/super/review")
    pg.wait_for_timeout(5000)
    result["url"] = pg.url
    result["text_head"] = pg.inner_text("body")[:900]
    pg.screenshot(path=f"{OUT}/super-review-delta2.png", full_page=False)
    browser.close()
json.dump(result, open(f"{OUT}/super_review_result_delta2.json", "w"), ensure_ascii=False, indent=1)
print(result["url"])
print(result["text_head"][:600])
