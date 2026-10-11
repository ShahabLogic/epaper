import asyncio, sys
from playwright.async_api import async_playwright
BASE = "http://127.0.0.1:3001"
ACCOUNTS = [("teacher@school.pk","physics123"),("principal@school.pk","principal123"),("super@paperdesk.pk","super123")]
async def run(email, pw):
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width":1366,"height":900})
        pg = await ctx.new_page()
        calls = []
        async def on_resp(r):
            if "/api/" not in r.url: return
            hdr = (await r.request.all_headers()).get("authorization","")
            body = ""
            if r.status >= 400:
                try: body = (await r.text())[:160]
                except Exception: body = "?"
            calls.append((r.status, r.request.method, r.url.replace(BASE,""), "auth" if hdr else "NO-AUTH", body))
        pg.on("response", lambda r: asyncio.ensure_future(on_resp(r)))
        await pg.goto(BASE+"/login", wait_until="networkidle")
        await pg.fill("#email", email); await pg.fill("#password", pw)
        await pg.get_by_role("button", name="Sign in").click()
        await pg.wait_for_timeout(7000)
        tok = await pg.evaluate("() => localStorage.getItem('rsp_token') ? 'present' : 'absent'")
        body = (await pg.inner_text("body"))[:240].replace("\n"," | ")
        print(f"\n### {email}\n url: {pg.url.replace(BASE,'')}\n token: {tok}\n body: {body}")
        for c in calls: print("  ", c)
        await pg.screenshot(path=f"/tmp/repro/{email.split('@')[0]}-test.png")
        await b.close()
async def main():
    for e,p_ in ACCOUNTS: await run(e,p_)
asyncio.run(main())
