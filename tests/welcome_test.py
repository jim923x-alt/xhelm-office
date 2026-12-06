#!/usr/bin/env python3
"""Landing page checks + screenshots. Usage: welcome_test.py <demo_dir> <run> [shots]"""
import asyncio, sys, json, re
from pathlib import Path
from playwright.async_api import async_playwright
HERE = Path(sys.argv[1]); RUN = int(sys.argv[2]); SHOTS = len(sys.argv) > 3; BASE = "http://127.0.0.1:3330"; PASS = (HERE / ".passcode").read_text().strip()
OUT = Path(__file__).resolve().parents[1] / "screenshots-landing"; OUT.mkdir(exist_ok=True); RES = []
def rec(n, ok, d=""): RES.append({"name": f"{n} r{RUN}", "ok": bool(ok), "detail": str(d)[:200]})
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        for (w, h, tag) in [(1440, 900, "desktop"), (820, 1180, "ipad"), (390, 844, "phone")]:
            ctx = await b.new_context(viewport={"width": w, "height": h}); pg = await ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("response", lambda x: errs.append(f"{x.status} {x.url}") if x.status >= 400 else None)
            await pg.goto(BASE + "/welcome"); rec(f"{tag} unauth /welcome shows login", await pg.locator("input[name=code]").count() == 1)
            await pg.fill("input[name=code]", PASS); await pg.click("button"); await pg.wait_for_selector("#bots .bot")
            await pg.goto(BASE + "/welcome"); await pg.wait_for_load_state("networkidle")
            imgs = await pg.evaluate("()=>[...document.images].map(i=>[i.getAttribute('src'),i.complete&&i.naturalWidth>0,i.alt.length>5])")
            rec(f"{tag} all {len(imgs)} images load with alt text", len(imgs) >= 11 and all(x[1] and x[2] for x in imgs), [x for x in imgs if not (x[1] and x[2])][:3])
            txt = await pg.inner_text("body")
            WRITER = ["Bots that do the office work. You make the calls.",
              "Built by a small commercial contractor for the paperwork side of the trades. Ask a question and Chief hands it to the right bot: bid questions go to your estimator, schedule questions go to your project manager. Nothing goes out until you press Send.",
              "See the demo", "xHelm gives a small contractor a team of AI bots you run from one screen, the way you'd run a crew.",
              "Each bot has one job, like estimating, project management or permits.",
              "Your bots learn from your thumbs-up and thumbs-down, and you pick the AI model they run on, including a local one that works offline.",
              "Your bots, one chat each.", "Each bot has one job, so you always know who's doing what.", "Tasks and routines in one place.",
              "See what each bot is working on right now and what it does on a schedule, like every morning.",
              "No digging through threads to find out where things stand.", "Chief hires new bots, and you approve.",
              "You tap yes, and the new bot starts out as a sandboxed trial.",
              "Nothing gets added without your OK.",
              "Bots draft. You press Send.", "I'm a small commercial plumbing and general contractor, still running my shop with 5 to 10 people.",
              "I built these bots for my own office first. Now they give me about an hour back on every bid.",
              "Pricing coming soon.", "DRAFT",
              "Not sure where bots fit?", "Fill out our questionnaire. We'll read your answers and hand you a plan"]
            flat = re.sub(r"\s+", " ", txt)
            for must in WRITER: rec(f"{tag} copy present: '{must[:40]}'", must in flat)
            rec(f"{tag} no company name RES", not re.search(r"\bRES\b", flat))
            rec(f"{tag} no dollar amounts", "$" not in flat)
            rec(f"{tag} no bookkeeping", "bookkeeping" not in flat.lower())
            for bad in ["Kansas", "Bluebird", "Riverside", "Granite", "Cornerstone", "Summit", "Maple", "Elm Street", "Lakeside", "Harbor", "Oak Park", "Midtown", "Westgate", "Northwind", "revolutionary", "supercharge", "AI-powered", "xhelm.ai", "annual", "/year", "testimonial", "bookkeeping", "$79", "$249", "$499", "/month", "file plans", "price requests", "every new bid", "goes to work", "Suggested prices", "3 seats", "8 seats", "15 seats"]:
                rec(f"{tag} no '{bad}' on page", bad.lower() not in flat.lower())
            rec(f"{tag} wordmark lowercase xhelm", (await pg.inner_text("nav .wm")).strip() == "xhelm")
            rec(f"{tag} hero uses brand background", "brand-hero.jpg" in await pg.evaluate("()=>getComputedStyle(document.querySelector('.hero')).backgroundImage"))
            rec(f"{tag} no forms / email capture", await pg.locator("form, input").count() == 0)
            rec(f"{tag} placeholder CTAs disabled", await pg.locator("button.ph").count() >= 1 and all([await pg.locator("button.ph").nth(i).is_disabled() for i in range(await pg.locator("button.ph").count())]))
            ext = await pg.evaluate("()=>[...document.links].map(a=>a.getAttribute('href')).filter(h=>!/^(#|\\/$|\\/)/.test(h))")
            rec(f"{tag} no external links", not ext, ext)
            rec(f"{tag} no horizontal overflow", await pg.evaluate("()=>document.documentElement.scrollWidth<=innerWidth+1"))
            rec(f"{tag} no errors", not errs, errs[:3])
            if SHOTS:
                await pg.screenshot(path=str(OUT / f"landing-{tag}-full.png"), full_page=True)
                await pg.screenshot(path=str(OUT / f"landing-{tag}-hero.png"))
                if tag == "desktop":
                    for sec in ["what", "features", "safety", "more", "consult", "built", "pricing"]:
                        await pg.locator("#" + sec).scroll_into_view_if_needed(); await pg.evaluate(f"()=>document.getElementById('{sec}').scrollIntoView()"); await pg.wait_for_timeout(300)
                        await pg.screenshot(path=str(OUT / f"landing-desktop-{sec}.png"))
            await ctx.close()
        await b.close()
    print(f"welcome run {RUN}: {sum(r['ok'] for r in RES)}/{len(RES)} passed")
    for r in RES:
        if not r["ok"]: print("FAIL", r["name"], r["detail"])
    Path(__file__).resolve().parent.joinpath(f"welcome-results-r{RUN}.json").write_text(json.dumps(RES, indent=1))
asyncio.run(main())
