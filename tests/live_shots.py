#!/usr/bin/env python3
"""Live screenshots of demo.xhelm.ai. Reads a session cookie file; never prints it."""
import json, asyncio, os
from pathlib import Path
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
COOKIE = Path(os.environ.get("LIVE_COOKIE", ROOT / ".live-cookie.json"))
OUT = Path(os.environ.get("LIVE_SHOTS_OUT", ROOT / "screenshots-live"))
OUT.mkdir(exist_ok=True)
BASE = "https://demo.xhelm.ai"

async def main():
    raw = json.loads(COOKIE.read_text())
    cookie = {
        "name": raw["name"],
        "value": raw["value"],
        "domain": raw.get("domain", "demo.xhelm.ai"),
        "path": raw.get("path", "/"),
        "httpOnly": bool(raw.get("httpOnly", True)),
        "secure": bool(raw.get("secure", True)),
        "sameSite": raw.get("sameSite", "Lax"),
    }
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        ctx = await browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        await ctx.add_cookies([cookie])
        pg = await ctx.new_page()

        async def snap(name, full=False):
            path = OUT / f"live-{name}.png"
            await pg.screenshot(path=str(path), full_page=full)
            print("wrote", path.name, path.stat().st_size)

        # App home: sidebar + chat
        await pg.goto(BASE + "/", wait_until="networkidle", timeout=30000)
        # confirm we are not on the login page
        body = await pg.inner_text("body")
        if "enter the demo passcode" in body.lower():
            raise SystemExit("LOGIN GATE still showing; cookie failed")
        await pg.wait_for_timeout(800)
        await snap("app-sidebar-chat")

        # Tasks for SWE
        if await pg.locator("#itabs button[data-t=tasks]").count():
            await pg.click("#itabs button[data-t=tasks]")
            await pg.wait_for_timeout(400)
        await snap("app-tasks")

        # Routines
        if await pg.locator("#itabs button[data-t=routines]").count():
            await pg.click("#itabs button[data-t=routines]")
            await pg.wait_for_timeout(400)
        await snap("app-routines")

        # Hire card in SWE chat — scroll the thread if needed
        card = pg.locator(".hire, .hirecard, [data-kind=hire], .card.hire, .msg.hire").first
        # try several selectors
        found = False
        for sel in [".hirecard", ".hire-card", ".msg.hire", "[data-hire]", ".card[data-kind=hire]", "text=sandboxed", "text=Approve", "text=Permit Tracker"]:
            loc = pg.locator(sel)
            if await loc.count():
                await loc.first.scroll_into_view_if_needed()
                found = True
                break
        print("hire-card-visible", found)
        await pg.wait_for_timeout(300)
        await snap("app-hire-card")

        # Learning / skills / model full views — click nav buttons
        async def click_label(*labels):
            for lab in labels:
                loc = pg.locator(f"button:has-text('{lab}'), a:has-text('{lab}'), [data-view] :text-is('{lab}')")
                if await loc.count():
                    await loc.first.click()
                    await pg.wait_for_timeout(500)
                    return lab
            return None

        went = await click_label("Learning", "+ Learning")
        print("opened", went)
        await snap("app-learning")

        went = await click_label("Skills")
        print("opened", went)
        await snap("app-skills")

        went = await click_label("Model & Keys", "Model & keys", "Model")
        print("opened", went)
        await snap("app-model")

        # Welcome
        await pg.goto(BASE + "/welcome", wait_until="networkidle", timeout=30000)
        body = await pg.inner_text("body")
        if "Pricing coming soon" not in body:
            raise SystemExit("welcome copy missing Pricing coming soon")
        await snap("welcome-hero")
        await snap("welcome-full", full=True)
        for sec, name in [("#what", "welcome-what"), ("#features", "welcome-features"),
                          ("#safety", "welcome-safety"), ("#consult", "welcome-consult"),
                          ("#built", "welcome-built"), ("#pricing", "welcome-pricing")]:
            if await pg.locator(sec).count():
                await pg.locator(sec).scroll_into_view_if_needed()
                await pg.wait_for_timeout(200)
                await snap(name)

        await browser.close()
    print("done")

asyncio.run(main())
