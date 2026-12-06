#!/usr/bin/env python3
"""Capture real screenshots of the new UI for the landing page (2x), crop, save as static/shot-*.jpg."""
import asyncio, sys, io
from pathlib import Path
from PIL import Image
from playwright.async_api import async_playwright
HERE = Path(sys.argv[1]); DEST = Path(sys.argv[2]); BASE = "http://127.0.0.1:3330"; PASS = (HERE / ".passcode").read_text().strip()
def save(png, name, box=None, maxw=1600):
    im = Image.open(io.BytesIO(png)).convert("RGB")
    if box: im = im.crop(tuple(int(v * 2) for v in box))
    if im.width > maxw: im = im.resize((maxw, round(im.height * maxw / im.width)), Image.LANCZOS)
    im.save(DEST / name, quality=84, optimize=True, progressive=True); print(name, im.size)
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        ctx = await b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2); pg = await ctx.new_page()
        await pg.goto(BASE + "/"); await pg.fill("input[name=code]", PASS); await pg.click("button"); await pg.wait_for_selector("#bots .bot")
        post = lambda path, body: pg.evaluate("([p,b])=>fetch(p,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}).then(r=>r.json())", [path, body])
        st = await pg.evaluate("()=>fetch('/api/state').then(r=>r.json())")
        er = next(r for r in st["office"]["routines"] if r["bot"] == "est" and r["on"]); await post("/api/office/routine/run", {"id": er["id"]})
        await pg.fill("#inp", "What's at risk and which bids are due?"); await pg.press("#inp", "Enter")
        await pg.wait_for_function("()=>document.querySelectorAll('#thread .msg.bot').length>=4"); await pg.wait_for_timeout(400)
        await pg.locator("#thread .fb button[data-v=up]").first.click(); await pg.wait_for_timeout(700)
        await pg.evaluate("()=>document.getElementById('thread').scrollTop=1e9"); await pg.wait_for_timeout(200)
        full = await pg.screenshot(); save(full, "shot-hero.jpg"); save(full, "shot-chat.jpg", (0, 0, 1068, 900))
        save(full, "shot-route.jpg", (288, 0, 1068, 900))
        await pg.click("#bots .bot[data-id=pam]"); await pg.wait_for_timeout(500)
        save(await pg.screenshot(), "shot-tasks.jpg", (700, 0, 1440, 900))
        await pg.click("#itabs button[data-t=routines]"); await pg.wait_for_timeout(200); await pg.locator("#ibody [data-run]").first.click(); await pg.wait_for_timeout(900)
        save(await pg.screenshot(), "shot-routines.jpg", (288, 0, 1440, 900))
        await pg.click("#bots .bot[data-id=swe]"); await pg.click("#itabs button[data-t=tasks]")
        await pg.fill("#inp", "Hire a bot to track permits and inspections"); await pg.press("#inp", "Enter"); await pg.wait_for_selector("#thread .hire [data-hire]")
        await pg.locator("#thread .hire").last.scroll_into_view_if_needed(); await pg.wait_for_timeout(300)
        save(await pg.screenshot(), "shot-hire.jpg", (0, 0, 1068, 900))
        card = pg.locator("#thread .hire").last; await card.locator("input").fill("Permit Pal"); await card.locator("[data-ok='1']").click()
        await pg.wait_for_selector("#thread .hire .done"); await pg.locator("#thread [data-open]").last.click(); await pg.wait_for_timeout(300)
        await pg.fill("#inp", "Check the Harbor Cafe permit"); await pg.press("#inp", "Enter"); await pg.wait_for_timeout(1800)
        await pg.click("#itabs button[data-t=tasks]"); await pg.wait_for_timeout(300)
        save(await pg.screenshot(), "shot-newbot.jpg")
        # learning: make one proposal exist via two unanswered requests
        await pg.click("#bots .bot[data-id=swe]")
        for q in ["Order more paper towels", "Paper towels are out again"]:
            await pg.fill("#inp", q); await pg.press("#inp", "Enter"); await pg.wait_for_timeout(1500)
        await post("/api/review", {}); await pg.wait_for_timeout(200)
        for v, nm in [("learn", "shot-learning.jpg"), ("model", "shot-model.jpg"), ("dash", "shot-dashboard.jpg")]:
            await pg.click(f"#navs .nav[data-v={v}]"); await pg.wait_for_timeout(900); save(await pg.screenshot(), nm)
        for (w, h, nm, drawer) in [(820, 1180, "shot-ipad-portrait.jpg", True), (1180, 820, "shot-ipad-landscape.jpg", False)]:
            c2 = await b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, has_touch=True); p2 = await c2.new_page()
            await p2.goto(BASE + "/?bot=pam"); await p2.fill("input[name=code]", PASS); await p2.click("button"); await p2.wait_for_selector("#bots .bot")
            await p2.goto(BASE + "/?bot=pam"); await p2.wait_for_selector("#bots .bot"); await p2.wait_for_timeout(400)
            if drawer: await p2.click("#infoBtn"); await p2.wait_for_timeout(400)
            im = await p2.screenshot(); save(im, nm, None, 1100 if drawer else 1400); await c2.close()
        await b.close()
asyncio.run(main())
