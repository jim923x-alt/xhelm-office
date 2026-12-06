import asyncio, json, sys, secrets, os
from pathlib import Path
from playwright.async_api import async_playwright
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PASS = (ROOT / ".passcode").read_text().strip()
URL = os.environ.get("DEMO_URL", "https://demo.xhelm.ai/")
OUT = str(ROOT / "hardtest-shots") + "/"
RES = []
def rec(n, ok, d=""): RES.append({"name": n, "ok": bool(ok), "detail": str(d)[:200]})
async def run(p, r):
    b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    pg = await (await b.new_context(viewport={"width": 1400, "height": 900})).new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text + " @" + str((m.location or {}).get("url"))) if m.type == "error" else None)
    dialogs = []; bad = []
    pg.on("response", lambda resp: bad.append(resp.url) if resp.status == 404 else None)
    async def ondlg(d):
        dialogs.append(d.message); await (d.dismiss() if "Download" in d.message else d.accept())
    pg.on("dialog", lambda d: asyncio.ensure_future(ondlg(d)))
    st = await pg.request.get(URL + "api/models"); rec(f"unauth /api/models 401 r{r}", st.status == 401, st.status)
    await pg.goto(URL); await pg.fill("input[name=code]", PASS); await pg.click("button"); await pg.wait_for_selector("#bots .bot", timeout=15000)
    await pg.click("#tabs button[data-t=model]"); await pg.wait_for_selector("#mprov", timeout=10000)
    t = await pg.inner_text("#tab-model"); rec(f"panel shows main model Local r{r}", "In use now: Local" in t, t[:80])
    rec(f"5 task rows r{r}", await pg.locator("select[data-task]").count() == 5)
    rec(f"3 Llama download options r{r}", all(x in t for x in ("llama", "Llama 3.2 1B", "Llama 3.2 3B", "Llama 3.1 8B")), "")
    await pg.select_option("#mprov", "grok"); await pg.wait_for_selector("#mkey")
    rec(f"key field is masked password r{r}", await pg.get_attribute("#mkey", "type") == "password")
    k = "uitest-" + secrets.token_hex(10)
    await pg.fill("#mkey", k); await pg.click("#msavekey"); await pg.wait_for_selector(".msgok", timeout=8000)
    ph = await pg.get_attribute("#mkey", "placeholder"); html = await pg.content()
    rec(f"saved key shows only last 4 r{r}", ph.endswith(k[-4:]) and k not in html and await pg.input_value("#mkey") == "", ph[-6:])
    await pg.click("#mclear"); await pg.wait_for_timeout(1200)
    rec(f"remove key works r{r}", "Key removed" in await pg.inner_text("#tab-model"), "")
    await pg.select_option("#mprov", "local")
    btn = pg.locator("[data-pull]").first
    if await btn.count():
        await btn.click(); await pg.wait_for_timeout(1500)
        m = json.loads(await (await pg.request.get(URL + "api/models")).text())
        rec(f"download shows size/RAM/disk warning and cancel does nothing r{r}", dialogs and "GB" in dialogs[-1] and m["pull"]["state"] != "running", dialogs[-1][:120] if dialogs else "no dialog")
    await pg.screenshot(path=OUT + f"model-panel-r{r}.png", full_page=False)
    await pg.wait_for_timeout(500)
    real_errs = [e for e in errs if not e.endswith("/favicon.ico")]
    rec(f"no JS errors (favicon 404 ignored) r{r}", not real_errs, (errs[:3], bad[:3]))
    await b.close()
async def main():
    async with async_playwright() as p:
        for r in (1, 2, 3): await run(p, r)
    print(f"{sum(x['ok'] for x in RES)}/{len(RES)}")
    for x in RES:
        if not x["ok"]: print("FAIL", x)
asyncio.run(main())
