import asyncio, re, json, sys
from pathlib import Path
from playwright.async_api import async_playwright
ROOT = Path(__file__).resolve().parents[1]
PASS = (ROOT / ".passcode").read_text().strip()
URL = "http://127.0.0.1:3330/"; OUT = str(ROOT / "classic-shots") + "/"
RES = []
def rec(n, ok, d=""): RES.append({"name": n, "ok": bool(ok), "detail": str(d)[:250]})
async def run(p, r):
    b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = await b.new_context(viewport={"width": 1440, "height": 950}); pg = await ctx.new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append("pageerror " + str(e))); pg.on("response", lambda x: errs.append(f"http {x.status} {x.url}") if x.status >= 400 and "favicon" not in x.url else None); pg.on("console", lambda m: errs.append("console " + m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    await pg.goto(URL); await pg.fill("input[name=code]", "definitely-wrong"); await pg.click("button")
    rec(f"UI wrong passcode shows warning r{r}", await pg.locator("text=Wrong passcode").count() == 1)
    rec(f"UI wrong passcode no app r{r}", await pg.locator("#bots").count() == 0)
    await pg.fill("input[name=code]", PASS); await pg.click("button"); await pg.wait_for_selector("#bots .bot", timeout=15000); await pg.goto(URL + "classic"); await pg.wait_for_selector("#bots .bot", timeout=15000)
    bots = pg.locator("#bots .bot"); rec(f"UI 3 bots r{r}", await bots.count() == 3, await bots.count())
    labels = [await bots.nth(i).locator(".st").inner_text() for i in range(await bots.count())]
    rec(f"UI every bot has text status label r{r}", all(re.search(r"(Online|Offline|Typing|Routing)", l) for l in labels), labels)
    rec(f"UI every bot icon renders svg/img r{r}", all([await bots.nth(i).locator("svg, img").count() > 0 for i in range(3)]), "")
    rec(f"UI SWE pinned first with CHIEF tag r{r}", (await bots.nth(0).inner_text()).startswith("SWE") and "CHIEF" in await bots.nth(0).inner_text())
    # tasks
    exp = [("Pam (bot)", 7), ("Estimator (bot)", 5), ("Alex (office)", 4), ("Jordan (field)", 6), ("Sam (field)", 3)]
    for i, (o, n) in enumerate(exp):
        btn = pg.locator(".tcount").nth(i); txt = await btn.inner_text()
        await btn.click(); await pg.wait_for_timeout(150)
        items = await pg.locator(".tpanel .titem").count(); hd = await pg.locator(".tpanel .hd span").inner_text()
        st_txt = await pg.locator(".tpanel .ts").all_inner_texts()
        rec(f"UI {o} count {n} == list length r{r}", txt.startswith(str(n)) and items == n and hd == f"{o}: {n} open tasks", (txt, items, hd))
        rec(f"UI {o} statuses written in words r{r}", all(s.startswith("Status: ") and len(s) > 9 for s in st_txt), st_txt[:2])
        if i == 0 and r == 1: await pg.screenshot(path=OUT + "02-pam-tasks-expanded.png")
        exp_attr = await pg.locator(".tcount").nth(i).get_attribute("aria-expanded")
        if i % 2: await pg.locator(".tpanel .x").click()
        else: await pg.locator(".tcount").nth(i).click()
        await pg.wait_for_timeout(150)
        rec(f"UI {o} collapses ({'Close' if i%2 else 'toggle'}) r{r}", await pg.locator(".tpanel").count() == 0 and exp_attr == "true")
    if r == 1: await pg.screenshot(path=OUT + "01-dashboard.png")
    rec(f"UI activity feed has entries r{r}", await pg.locator("#feed li").count() > 0, await pg.locator("#feed li").count())
    # XSS
    await pg.fill("#inp", '<img src=x onerror="window.__xss=1"><b>bold</b>'); await pg.press("#inp", "Enter")
    await pg.wait_for_timeout(2600)
    rec(f"UI injected HTML rendered as text, not executed r{r}", await pg.evaluate("window.__xss") is None and await pg.locator("#thread b").count() == 0 and await pg.locator("#thread >> text=<b>bold</b>").count() > 0)
    await pg.fill("#inp", "What's at risk and which bids are due?"); await pg.press("#inp", "Enter")
    await pg.wait_for_timeout(2800)
    th = await pg.locator("#thread").inner_text()
    rec(f"UI chief fan-out labelled Pam/Estimator via SWE r{r}", "pam · via swe" in th.lower() and "estimator · via swe" in th.lower() and "Routing to Pam and Estimator" in th, th[-300:])
    fbs = await pg.locator("#thread .fb button").all_inner_texts()
    rec(f"UI feedback buttons have words r{r}", fbs and all(("helpful" in t.lower()) for t in fbs), fbs[:2])
    await pg.locator("#thread .fb button[data-v=up]").last.click(); await pg.wait_for_timeout(800)
    rec(f"UI thumbs-up shows 'Rated: Helpful' r{r}", await pg.locator("#thread .rated", has_text="Rated: Helpful").count() > 0)
    dl = await pg.locator("#deleg .dl").all_inner_texts()
    rec(f"UI Delegated card lists Pam & Estimator with text status r{r}", any(t.startswith("Pam") for t in dl) and any(t.startswith("Estimator") for t in dl) and all(("Answered" in t or "Unanswered" in t) for t in dl), dl[:2])
    if r == 1: await pg.screenshot(path=OUT + "03-swe-chief-fanout.png")
    await pg.click("#tabs button[data-t=skills]"); await pg.wait_for_timeout(300)
    tw = pg.locator(".sk.proposed", has_text="towels")
    rec(f"UI towels proposal pending with Approve/Reject r{r}", await tw.count() == 1 and await tw.locator("text=Proposed · needs approval").count() == 1 and await tw.locator("button.ok").count() == 1, await tw.count())
    tags = await pg.locator(".sk .tag").all_inner_texts()
    rec(f"UI skill tags are words not color-only r{r}", tags and all(len(t) > 3 for t in tags), set(tags))
    if r == 1: await pg.screenshot(path=OUT + "04-skills-tab.png", full_page=False)
    # UI reject click on a test proposal (not towels)
    other = pg.locator(".sk.proposed").filter(has_not_text="towels")
    if await other.count():
        name = await other.first.locator(".nm").inner_text(); await other.first.locator("button.no").click(); await pg.wait_for_timeout(900)
        rec(f"UI Reject click marks proposal Rejected r{r}", await pg.locator(".sk.rejected", has_text=name).locator("text=Rejected").count() >= 1, name)
    await pg.click("#tabs button[data-t=lessons]"); await pg.wait_for_timeout(300)
    rec(f"UI lessons tab lists outcomes r{r}", await pg.locator("#tab-lessons .les").count() > 0)
    if r == 1: await pg.screenshot(path=OUT + "05-lessons-tab.png")
    # mobile
    await pg.set_viewport_size({"width": 390, "height": 844}); await pg.wait_for_timeout(300)
    if r == 1: await pg.screenshot(path=OUT + "06-mobile.png")
    rec(f"UI mobile viewport chat usable r{r}", await pg.locator("#inp").is_visible())
    rec(f"UI no JS console/page errors r{r}", not errs, errs[:3])
    await b.close()
async def main():
    async with async_playwright() as p:
        for r in (1, 2, 3): await run(p, r)
    (ROOT / "classic-shots").mkdir(exist_ok=True); json.dump(RES, open(ROOT / "classic-shots" / "browser-results.json", "w"), indent=1)
    print(f"{sum(x['ok'] for x in RES)}/{len(RES)} passed")
    for x in RES:
        if not x["ok"]: print("FAIL", x["name"], x["detail"])
asyncio.run(main())
