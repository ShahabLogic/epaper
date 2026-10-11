import asyncio, time, sys
from playwright.async_api import async_playwright
BASE="http://127.0.0.1:3001"
BAD="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiI5OTkiLCJyb2xlIjoidGVhY2hlciIsInNjaG9vbCI6MX0.AAAA"
INIT="""
(() => {
  const T0 = performance.now();
  const log = (m) => { (window.__trace ||= []).push(((performance.now()-T0)|0) + 'ms ' + m); };
  const si = localStorage.setItem.bind(localStorage), ri = localStorage.removeItem.bind(localStorage);
  localStorage.setItem = (k,v) => { log('setItem '+k+' '+(k==='rsp_token'? v.slice(-6):'')); return si(k,v); };
  localStorage.removeItem = (k) => { log('removeItem '+k); return ri(k); };
  const of = window.fetch; window.fetch = (u, o={}) => { const h = new Headers(o.headers||{}); log('fetch '+String(u).replace(location.origin,'')+' auth='+(h.get('Authorization')||'NONE').slice(-6)); return of(u,o); };
  addEventListener('beforeunload', () => log('beforeunload'));
})();
"""
async def main(pre):
    async with async_playwright() as p:
        b=await p.chromium.launch(); ctx=await b.new_context(); await ctx.add_init_script(INIT)
        pg=await ctx.new_page()
        pg.on("framenavigated", lambda f: print("  NAV", f.url.replace(BASE,'')) if f==pg.main_frame else None)
        pg.on("response", lambda r: print("  RESP", r.status, r.url.replace(BASE,'')) if '/api/' in r.url and r.status>=400 else None)
        await pg.goto(BASE+"/login", wait_until="networkidle")
        await pg.evaluate("t=>localStorage.setItem('rsp_token',t)", BAD)
        await pg.evaluate("()=>{localStorage.setItem('rsp_user', JSON.stringify({id:999,role:'teacher',school_id:1,name:'x',email:'x'}))}")
        await pg.goto(BASE+"/login", wait_until="networkidle")
        print("after goto /login (token stored) url:", pg.url.replace(BASE,''))
        await pg.wait_for_timeout(3000)
        print("url before typing:", pg.url.replace(BASE,''))
        if "/login" in pg.url:
            await pg.fill("#email","teacher@school.pk"); await pg.fill("#password","physics123")
            await pg.get_by_role("button", name="Sign in").click()
        await pg.wait_for_timeout(6000)
        print("FINAL url:", pg.url.replace(BASE,''), "token:", await pg.evaluate("()=>!!localStorage.getItem('rsp_token')"))
        print("TRACE:"); [print("  ",x) for x in await pg.evaluate("()=>window.__trace||[]")]
        await b.close()
asyncio.run(main(BAD))
