import asyncio
from playwright.async_api import async_playwright
BASE = "http://127.0.0.1:3001"
async def scenario(name, pre_token, email, pw, after):
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width":1366,"height":900})
        pg = await ctx.new_page()
        calls = []
        async def on_resp(r):
            if "/api/" in r.url and r.status >= 400:
                try: t = (await r.text())[:120]
                except Exception: t = "?"
                calls.append((r.status, r.request.method, r.url.replace(BASE,""), t))
        pg.on("response", lambda r: asyncio.ensure_future(on_resp(r)))
        await pg.goto(BASE+"/login", wait_until="networkidle")
        if pre_token:
            await pg.evaluate("t => localStorage.setItem('rsp_token', t)", pre_token)
            await pg.reload(wait_until="networkidle")
        await pg.fill("#email", email); await pg.fill("#password", pw)
        await pg.get_by_role("button", name="Sign in").click()
        await pg.wait_for_timeout(5000)
        out = [f"url={pg.url.replace(BASE,'')}"]
        if after == "reload":
            await pg.reload(wait_until="networkidle"); await pg.wait_for_timeout(3000)
            out.append(f"after reload url={pg.url.replace(BASE,'')}")
        elif after == "nav-analytics":
            await pg.goto(BASE+"/admin/analytics", wait_until="networkidle"); await pg.wait_for_timeout(4000)
            out.append(f"after goto analytics url={pg.url.replace(BASE,'')}")
        tok = await pg.evaluate("() => localStorage.getItem('rsp_token') ? 'present' : 'absent'")
        print(f"\n## {name}: {' '.join(out)} token={tok} errors={calls}")
        await b.close()
async def main():
    bad = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiI5OTkiLCJyb2xlIjoidGVhY2hlciIsInNjaG9vbCI6MX0.AAAA"
    await scenario("A clean", None, "teacher@school.pk", "physics123", "reload")
    await scenario("B stale garbage token", bad, "teacher@school.pk", "physics123", "reload")
    await scenario("C principal then analytics", None, "principal@school.pk", "principal123", "nav-analytics")
    await scenario("D wrong password", None, "teacher@school.pk", "wrong-pass-123", "none")
asyncio.run(main())
