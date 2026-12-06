#!/usr/bin/env python3
"""Headless Chrome checks + screenshots for the new xHelm bot UI. Never prints the passcode.
Usage: ui_test.py <demo_dir> <run_no> [base_url] [shots]"""
import asyncio, json, sys, re, time, urllib.request
from pathlib import Path
from playwright.async_api import async_playwright
HERE = Path(sys.argv[1]); RUN = int(sys.argv[2]); BASE = sys.argv[3] if len(sys.argv) > 3 else "http://127.0.0.1:3330"; SHOTS = len(sys.argv) > 4 and sys.argv[4] == "shots"
PASS = (HERE / ".passcode").read_text().strip(); OUT = Path(__file__).resolve().parents[1] / "screenshots-app"; OUT.mkdir(exist_ok=True)
RES = []
def rec(n, ok, d=""): RES.append({"name": f"{n} r{RUN}", "ok": bool(ok), "detail": str(d)[:250]})
async def shot(pg, name, full=False):
    if SHOTS: await pg.screenshot(path=str(OUT / name), full_page=full)
async def login(ctx):
    pg = await ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append("pageerror " + str(e)))
    pg.on("console", lambda m: errs.append("console " + m.text) if m.type == "error" else None)
    pg.on("response", lambda x: errs.append(f"http {x.status} {x.url}") if x.status >= 400 else None)
    await pg.goto(BASE + "/"); await pg.fill("input[name=code]", PASS); await pg.click("button")
    await pg.wait_for_selector("#bots .bot", timeout=15000); await pg.wait_for_timeout(300)
    return pg, errs
async def api(pg, path, body): return await pg.evaluate("([p,b])=>fetch(p,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}).then(r=>r.json())", [path, body])
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        ctx = await b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        pg, errs = await login(ctx)
        bots = pg.locator("#bots .bot"); n = await bots.count()
        rec("3 bots in sidebar", n == 3, n)
        secs = await pg.locator("#bots .sec").all_inner_texts(); rec("sections Chief/Office/Estimating", [s.strip().upper() for s in secs] == ["CHIEF", "OFFICE", "ESTIMATING"], secs)
        for i in range(n):
            t = await bots.nth(i).inner_text(); job = await bots.nth(i).locator(".job").inner_text(); stt = await bots.nth(i).locator(".st").inner_text()
            rec(f"bot {i} has name, job line, text status", len(job) > 10 and re.search(r"Online|Typing|Routing", stt), (t[:40], stt))
            rec(f"bot {i} has icon", await bots.nth(i).locator("svg, .emo").count() > 0)
        rec("SWE first with CHIEF tag", (await bots.nth(0).inner_text()).startswith("SWE") and "CHIEF" in await bots.nth(0).inner_text())
        rec("logo image loads", await pg.evaluate("()=>{const i=document.querySelector('.brand img');return i.complete&&i.naturalWidth>0}"))
        # SWE chat: routed fan-out
        await pg.fill("#inp", "What's at risk and which bids are due?"); await pg.press("#inp", "Enter")
        await pg.wait_for_function("()=>document.querySelectorAll('#thread .msg.bot').length>=4", timeout=10000)
        srcs = await pg.locator("#thread .msg .src").all_inner_texts(); rec("fan-out labelled via SWE", any("PAM · VIA SWE" in s.upper() for s in srcs) and any("ESTIMATOR · VIA SWE" in s.upper() for s in srcs), srcs)
        rec("route pill shown", await pg.locator("#thread .msg.route").count() >= 1)
        await pg.locator("#thread .fb button[data-v=up]").first.click(); await pg.wait_for_timeout(500)
        rec("thumbs up shows Rated: Helpful", await pg.locator("text=Rated: Helpful").count() >= 1)
        await pg.click("#bots .bot[data-id=swe]"); await pg.wait_for_timeout(200)
        await shot(pg, "01-sidebar-chat.png")
        # info pane: tasks for Pam
        await pg.click("#bots .bot[data-id=pam]"); await pg.wait_for_timeout(300)
        rec("info pane title Pam", (await pg.inner_text("#ititle")) == "Pam")
        sumt = await pg.inner_text("#ibody .sum"); rec("task summary shows 4 statuses in words", all(w in sumt for w in ["Queued", "In progress", "For review", "Done"]), sumt)
        chips = await pg.locator("#ibody .task .chipst").all_inner_texts(); rec("every task chip has icon + word", len(chips) >= 8 and all(re.match(r"^[○◐⚑✓] (Queued|In progress|For review|Done)$", c) for c in chips), chips[:4])
        rec("overdue flagged with icon+word", await pg.locator("#ibody .over").count() >= 1 and "⚠ Overdue" in (await pg.locator("#ibody .over").first.inner_text()))
        await shot(pg, "02-tasks-pane.png")
        nrev = await pg.locator("#ibody .task.for_review").count()
        await pg.locator("#ibody .task.for_review [data-to=done]").first.click(); await pg.wait_for_timeout(600)
        rec("approve moves task out of For review", await pg.locator("#ibody .task.for_review").count() == nrev - 1, nrev)
        await pg.fill("#newt", "Call the Oak Park owner"); await pg.press("#newt", "Enter"); await pg.wait_for_timeout(600)
        rec("add task appears as Queued", await pg.locator("#ibody .task.queued .tt", has_text="Call the Oak Park owner").count() == 1)
        # routines
        await pg.click("#itabs button[data-t=routines]"); await pg.wait_for_timeout(200)
        tg = pg.locator("#ibody .tog"); rec("3 routines for Pam with toggles", await tg.count() == 3, await tg.count())
        labs = await pg.locator("#ibody .tog .l").all_inner_texts(); rec("toggles say On/Off in words", all(l in ("On", "Off") for l in labs), labs)
        rec("schedules and last run shown", all("Last run:" in t for t in await pg.locator("#ibody .lr").all_inner_texts()))
        before = await tg.nth(0).get_attribute("aria-checked"); await tg.nth(0).click(); await pg.wait_for_timeout(600)
        after = await pg.locator("#ibody .tog").nth(0).get_attribute("aria-checked"); rec("toggle flips aria-checked + label", before != after and (await pg.locator("#ibody .tog .l").nth(0).inner_text()) == ("On" if after == "true" else "Off"), (before, after))
        await pg.locator("#ibody .tog").nth(0).click(); await pg.wait_for_timeout(500)
        await pg.locator("#ibody [data-run]").first.click(); await pg.wait_for_timeout(900)
        rec("run now posts routine message in chat", await pg.locator("#thread .msg.routine").count() >= 1 and "simulated" in (await pg.locator("#thread .msg.routine").last.inner_text()))
        await shot(pg, "03-routines-pane.png")
        # unread
        st = await pg.evaluate("()=>fetch('/api/state').then(r=>r.json())")
        er = next(r for r in st["office"]["routines"] if r["bot"] == "est" and r["on"])
        await api(pg, "/api/office/routine/run", {"id": er["id"]}); await pg.wait_for_timeout(6800)
        un = pg.locator("#bots .bot[data-id=est] .unread"); rec("unread badge on Estimator with number+word", await un.count() == 1 and re.match(r"^\d+ new$", await un.inner_text()), await un.count())
        await pg.click("#bots .bot[data-id=est]"); await pg.wait_for_timeout(800)
        st = await pg.evaluate("()=>fetch('/api/state').then(r=>r.json())"); rec("opening bot clears unread", st["office"]["unread"]["est"] == 0 and await pg.locator("#bots .bot[data-id=est] .unread").count() == 0, st["office"]["unread"])
        # XSS
        await pg.fill("#inp", "<img src=x onerror=window.__x=1> status of Harbor"); await pg.press("#inp", "Enter"); await pg.wait_for_timeout(1800)
        rec("injected html shown as text, not run", await pg.evaluate("()=>window.__x===undefined") and await pg.locator("#thread img").count() == 0)
        # hire
        await pg.click("#hireBtn"); await pg.wait_for_timeout(200)
        rec("Hire button opens SWE with prefilled ask", (await pg.input_value("#inp")).startswith("Hire a bot to ") and (await pg.inner_text("#ititle")) == "SWE")
        await pg.fill("#inp", "Hire a bot to track permits and inspections"); await pg.press("#inp", "Enter")
        await pg.wait_for_selector("#thread .hire [data-hire]", timeout=10000)
        card = pg.locator("#thread .hire").last; ct = await card.inner_text()
        rec("hire card shows approval, reports-to, tools, will-never", all(w in ct for w in ["APPROVAL NEEDED", "Reports to", "Tools", "Will never", "Approve", "Decline"]), ct[:120])
        rec("hire card name prefilled Permit Tracker", await card.locator("input").input_value() == "Permit Tracker")
        rec("sidebar unchanged before approval", await pg.locator("#bots .bot").count() == 3)
        await card.scroll_into_view_if_needed(); await shot(pg, "04-hire-card.png")
        await card.locator("input").fill("Permit Pal"); await card.locator("[data-ok='1']").click()
        await pg.wait_for_selector("#thread .hire .done", timeout=8000)
        rec("card shows Approved by you", "Approved by you" in await pg.locator("#thread .hire .done").last.inner_text())
        nb = pg.locator("#bots .bot", has_text="Permit Pal"); rec("new bot in sidebar with TRIAL tag", await nb.count() == 1 and "TRIAL" in await nb.inner_text())
        secs = await pg.locator("#bots .sec").all_inner_texts(); rec("new bot under Office section", "OFFICE" in [s.upper() for s in secs])
        await shot(pg, "05-hired-approved.png")
        await pg.locator("#thread [data-open]").last.click(); await pg.wait_for_timeout(400)
        rec("open new bot shows its hello", "Permit Pal" in await pg.inner_text("#thread") and (await pg.inner_text("#ititle")) == "Permit Pal")
        await pg.click("#itabs button[data-t=tasks]"); await pg.fill("#inp", "Check the Harbor Cafe permit"); await pg.press("#inp", "Enter"); await pg.wait_for_timeout(1800)
        rec("hired bot answers simulated, task queued", "SIMULATED" in await pg.inner_text("#thread") and await pg.locator("#ibody .task.queued .tt", has_text="Check the Harbor Cafe permit").count() == 1)
        await pg.click("#itabs button[data-t=about]"); await pg.wait_for_timeout(200)
        rec("about shows tools + will never", "Will never" in await pg.inner_text("#ibody"))
        await shot(pg, "06-hired-bot-chat.png")
        # second card -> decline
        await pg.click("#bots .bot[data-id=swe]"); await pg.fill("#inp", "We need a new bot for safety talks"); await pg.press("#inp", "Enter")
        await pg.wait_for_selector("#thread .hire [data-ok='0']", timeout=8000); await pg.locator("#thread .hire [data-ok='0']").last.click(); await pg.wait_for_timeout(800)
        rec("decline leaves no new bot", await pg.locator("#bots .bot").count() == 4 and "Declined by you" in await pg.locator("#thread .hire .done").last.inner_text())
        # full views
        await pg.click("#navs .nav[data-v=dash]"); await pg.wait_for_timeout(300)
        rec("dashboard renders cards", await pg.locator("#view .card").count() >= 6)
        rec("team board lists 4 bots", await pg.locator("#view .team").count() == 4)
        btn = pg.locator("#view [data-own]").first; await btn.click(); await pg.wait_for_timeout(200)
        rec("people tasks expand", await pg.locator("#view .hlist li").count() >= 3)
        await shot(pg, "07-dashboard.png")
        await pg.locator("#view .team").nth(1).click(); await pg.wait_for_timeout(300); rec("team row opens bot chat", (await pg.inner_text("#ititle")) == "Pam")
        await pg.click("#navs .nav[data-v=learn]"); await pg.wait_for_timeout(300); rec("learning view renders", "Learning loop" in await pg.inner_text("#view"))
        await shot(pg, "08-learning.png")
        await pg.click("#navs .nav[data-v=skills]"); await pg.wait_for_timeout(300); rec("skills view shows Permit Pal skill", "Permit Pal duties" in await pg.inner_text("#view"))
        await pg.click("#navs .nav[data-v=model]"); await pg.wait_for_selector("#tab-model .card", timeout=8000); rec("model picker renders", "Main model" in await pg.inner_text("#view"))
        await shot(pg, "09-model.png")
        rec("no JS / HTTP errors desktop", not errs, errs[:3])
        # iPad portrait
        for (w, h, nm) in [(820, 1180, "10-ipad-portrait.png"), (1180, 820, "11-ipad-landscape.png"), (390, 844, "12-phone.png")]:
            c2 = await b.new_context(viewport={"width": w, "height": h}, has_touch=True, device_scale_factor=1)
            p2, e2 = await login(c2); await p2.click("#bots .bot[data-id=pam]") if w >= 700 else None; await p2.wait_for_timeout(300)
            sw = await p2.evaluate("()=>document.getElementById('side').getBoundingClientRect().width")
            ov = await p2.evaluate("()=>document.documentElement.scrollWidth<=window.innerWidth+1")
            rec(f"{w}x{h} no horizontal overflow", ov)
            if w == 820: rec("iPad portrait compact sidebar", 80 <= sw <= 90, sw)
            if w == 1180: rec("iPad landscape full sidebar", sw > 250, sw)
            if w >= 700:
                await p2.click("#infoBtn"); await p2.wait_for_timeout(400)
                x = await p2.evaluate("()=>document.getElementById('info').getBoundingClientRect().left")
                rec(f"{w} info drawer opens", x < w - 100, x); await shot(p2, nm)
                await p2.click("#infoClose"); await p2.wait_for_timeout(300)
            else:
                await p2.click("#menuBtn"); await p2.wait_for_timeout(400)
                x = await p2.evaluate("()=>document.getElementById('side').getBoundingClientRect().left"); rec("phone menu opens sidebar", x >= -1, x)
                await shot(p2, nm); await p2.click("#bots .bot[data-id=est]"); await p2.wait_for_timeout(300)
                rec("phone pick bot closes drawer", await p2.evaluate("()=>!document.body.classList.contains('side-open')"))
            tsz = await p2.evaluate("()=>Math.min(...[...document.querySelectorAll('#send .go,#bots .bot,.tabs button')].filter(e=>e.offsetParent).map(e=>e.getBoundingClientRect().height))")
            rec(f"{w} touch targets >= 36px", tsz >= 36, tsz)
            rec(f"{w} no JS errors", not e2, e2[:2]); await c2.close()
        # classic still works
        await pg.goto(BASE + "/classic"); await pg.wait_for_selector("#bots .bot", timeout=8000)
        rec("classic UI still loads with all bots", await pg.locator("#bots .bot").count() == 4)
        await b.close()
    p = sum(r["ok"] for r in RES); print(f"ui run {RUN}: {p}/{len(RES)} passed")
    for r in RES:
        if not r["ok"]: print("FAIL", r["name"], r["detail"][:200])
    Path(__file__).resolve().parent.joinpath(f"ui-results-r{RUN}.json").write_text(json.dumps(RES, indent=1))
asyncio.run(main())
