"""G-2: login page screenshot + demo-panel presence check.  usage: g2_login_check.py <base_url> <label> <expect: present|absent>"""
import sys, json, time
sys.path.insert(0, "/home/user/scripts")
from _browser import sync_playwright  # noqa: E402

base, label, expect = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
out = f"/home/user/docs/evidence/g2/login-{label}-1366.png"
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"])
    pg = b.new_page(viewport={"width": 1366, "height": 900})
    pg.goto(f"{base}/login", wait_until="networkidle", timeout=120000)
    try:
        pg.wait_for_selector("[data-testid=demo-accounts]", timeout=6000)
    except Exception:
        pass
    time.sleep(1)
    panel = pg.locator("[data-testid=demo-accounts]").count()
    email_inputs = pg.locator("input[type=email]").count()
    pw_value = pg.eval_on_selector("input[type=password]", "e => e.value") if pg.locator("input[type=password]").count() else None
    pg.screenshot(path=out, full_page=True)
    result = {"label": label, "url": f"{base}/login", "demo_panel_count": panel,
              "email_inputs": email_inputs, "password_prefilled": bool(pw_value), "expected_panel": expect,
              "screenshot": out, "pass": (panel > 0) == (expect == "present") and not pw_value}
    print(json.dumps(result, indent=1))
    b.close()
sys.exit(0 if result["pass"] else 1)
