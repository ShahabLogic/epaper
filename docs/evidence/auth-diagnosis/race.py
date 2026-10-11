import asyncio
from playwright.async_api import async_playwright
BASE="http://127.0.0.1:3001"
BAD="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiI5OTkiLCJyb2xlIjoidGVhY2hlciIsInNjaG9vbCI6MX0.AAAA"
async def main():
    async with async_playwright() as p:
        b=await p.chromium.launch(); ctx=await b.new_context()
        async def delayed(route, req):
            # hold stale-token API calls for 4s, the way a slow network would
            if BAD in (req.headers.get("authorization") or ""):
                await asyncio.sleep(4)
            await route.continue_()
        await ctx.route("**/api/**", delayed)
        pg=await ctx.new_page()
        pg.on("framenavigated", lambda f: print("  NAV", f.url.replace(BASE,'')) if f==pg.main_frame else None)
        await pg.goto(BASE+"/login", wait_until="networkidle")
        await pg.evaluate("t=>localStorage.setItem('rsp_token',t)", BAD)
        await pg.evaluate("()=>localStorage.setItem('rsp_user', JSON.stringify({id:999,role:'teacher',school_id:1,name:'x',email:'x'}))")
        await pg.evaluate("()=>localStorage.setItem('rsp_landing','/teacher')")
        await pg.goto(BASE+"/teacher", wait_until="domcontentloaded")
        await pg.wait_for_timeout(2500)   # stale calls now pending
        print("url before sign-in:", pg.url.replace(BASE,''), "token:", await pg.evaluate("()=>localStorage.getItem('rsp_token')?'present':'absent'"))
        await pg.goto(BASE+"/login", wait_until="domcontentloaded")
        await pg.wait_for_timeout(1500)
        print("login form visible:", await pg.locator('#email').count()>0, "url:", pg.url.replace(BASE,''))
        await pg.fill("#email","teacher@school.pk"); await pg.fill("#password","physics123")
        await pg.get_by_role("button", name="Sign in").click()
        await pg.wait_for_timeout(9000)
        print("FINAL url:", pg.url.replace(BASE,''), "token:", await pg.evaluate("()=>localStorage.getItem('rsp_token')?'present':'absent'"))
        print("body:", (await pg.inner_text("body"))[:150].replace("\n"," | "))
        await b.close()
asyncio.run(main())
