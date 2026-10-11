import asyncio
from playwright.async_api import async_playwright
BASE="http://127.0.0.1:3001"
BAD="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiI5OTkiLCJyb2xlIjoidGVhY2hlciIsInNjaG9vbCI6MX0.AAAA"
async def main():
    async with async_playwright() as p:
        b=await p.chromium.launch(); ctx=await b.new_context()
        async def delayed(route, req):
            if BAD in (req.headers.get("authorization") or ""):
                await asyncio.sleep(4)      # stale-token call still in flight
            await route.continue_()
        await ctx.route("**/api/**", delayed)
        tabB=await ctx.new_page()           # tab B: the sign-in form
        await tabB.goto(BASE+"/login", wait_until="networkidle")
        tabA=await ctx.new_page()           # tab A: an older page with an expired token
        await tabA.goto(BASE+"/login", wait_until="networkidle")
        await tabA.evaluate("t=>localStorage.setItem('rsp_token',t)", BAD)
        await tabA.evaluate("()=>localStorage.setItem('rsp_user', JSON.stringify({id:999,role:'teacher',school_id:1,name:'x',email:'x'}))")
        await tabA.evaluate("()=>localStorage.setItem('rsp_landing','/teacher')")
        await tabA.goto(BASE+"/teacher", wait_until="domcontentloaded")
        await tabA.wait_for_timeout(500)
        # tab B signs in while tab A's stale calls are pending
        await tabB.fill("#email","teacher@school.pk"); await tabB.fill("#password","physics123")
        await tabB.get_by_role("button", name="Sign in").click()
        await tabB.wait_for_timeout(8000)
        print("tab B url:", tabB.url.replace(BASE,''))
        print("tab B body:", (await tabB.inner_text("body"))[:160].replace("\n"," | "))
        print("token now:", await tabB.evaluate("()=>localStorage.getItem('rsp_token')?'present':'absent'"))
        print("tab A url:", tabA.url.replace(BASE,''))
        await tabB.goto(BASE+"/teacher", wait_until="networkidle"); await tabB.wait_for_timeout(2500)
        print("tab B reload url:", tabB.url.replace(BASE,''), "| body:", (await tabB.inner_text("body"))[:120].replace("\n"," | "))
        await b.close()
asyncio.run(main())
