#!/usr/bin/env python3
"""Real-Ollama tests: download/cancel/install a tiny real model (smollm2:135m, ~270 MB) through the demo API, use it, remove it;
offline tasks on the real llama3.1:8b while the cloud provider (mock) has a bad key. Isolated copy on :3332."""
import json, os, shutil, subprocess, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); import mt
from pathlib import Path
mt.T = Path("/tmp/xhd-rt"); mt.MKD = Path("/tmp/xhd-rt-mk"); mt.PORT = 3332
mt.ENV.update(PORT="3332", XHD_SECRETS_DIR="/tmp/xhd-rt/secrets", XHD_MASTER_KEY_FILE="/tmp/xhd-rt-mk/master.key",
              CHIEF_OLLAMA_URL="http://127.0.0.1:11434", XHD_LLM_TIMEOUT="90", XHD_EXTRA_MODELS="smollm2:135m=0.27")
def req(*a, **k): return mt.req(*a, port=3332, **k)
mt.req.__defaults__ = (None, None, 3332, 120)
TINY = "smollm2:135m"; O = "http://127.0.0.1:11434"
def tags(): return [m["name"] for m in json.loads(urllib.request.urlopen(O + "/api/tags", timeout=5).read())["models"]]
def odelete(n):
    try: urllib.request.urlopen(urllib.request.Request(O + "/api/delete", json.dumps({"model": n}).encode(), {"Content-Type": "application/json"}, method="DELETE"), timeout=30)
    except Exception: pass
rec = mt.rec
if __name__ == "__main__":
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    mp = subprocess.Popen(["/opt/homebrew/bin/python3", str(mt.SRC / "modeltest" / "mocks.py")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); time.sleep(0.8)
    try:
        assert mt.setup(); ck = mt.login()
        for r in range(1, runs + 1):
            odelete(TINY); time.sleep(1)
            mt.post(ck, "/api/models/pull", {"model": TINY, "confirm": True})
            for _ in range(200):
                p = mt.models(ck)["pull"]
                if p["state"] != "running" or p["pct"] > 0: break
                time.sleep(0.05)
            s, d, b = mt.post(ck, "/api/models/pull/cancel", {}); p = mt.wait_pull(ck, secs=30)
            rec("real", f"real pull cancel r{r}", (p["state"] == "cancelled" and TINY not in tags()) or p["state"] == "done", (p["state"], d.get("ok")))
            if p["state"] == "done": rec("real", f"(note) pull finished before cancel landed r{r}", True, "")
            odelete(TINY); time.sleep(1)
            s, d, b = mt.post(ck, "/api/models/pull", {"model": TINY}); rec("real", f"real pull asks confirm r{r}", d.get("needs_confirm"), d.get("message", "")[:120])
            s, d, b = mt.post(ck, "/api/models/pull", {"model": TINY, "confirm": True}); t0 = time.time(); p = mt.wait_pull(ck, secs=300)
            rec("real", f"real pull downloads + installs r{r}", p["state"] == "done" and TINY in tags(), (p["state"], p.get("error"), f"{time.time()-t0:.0f}s"))
            s, d, b = mt.post(ck, "/api/models/local", {"model": TINY}); rec("real", f"switch local model to {TINY} r{r}", s == 200, s)
            s, d, b = mt.post(ck, "/api/models/test", {"provider": "local"}); rec("real", f"tiny model answers r{r}", d.get("ok") is True, d.get("message", "")[:100])
            s, d, b = mt.post(ck, "/api/models/local", {"model": "llama3.1:8b"}); rec("real", f"switch back to llama3.1:8b r{r}", s == 200 and d["local"]["model"] == "llama3.1:8b", s)
            # offline tasks with cloud selected and bad key
            mt.post(ck, "/api/models/key", {"provider": "grok", "key": mt.newkey("grok", bad=True)}); mt.post(ck, "/api/models/select", {"provider": "grok", "model": "grok-x"})
            n = mt.nllm(ck, "est"); s, msgs = mt.chat(ck, "est", "price 12,000 at 18% markup"); m = mt.wait_llm(ck, "est", n, secs=90); lt = mt.last_task(ck, "markup")
            import server as SV
            ok = (m and m["engine"] == "local" and "llama3.1:8b" in m["text"] and SV.numbers_ok(m["text"].split("): ", 1)[1], "$12,000 18% $14,160 15.3% $2,160")) or (not m and lt and lt["engine"] == "local" and "numbers" in lt["note"])
            rec("real", f"markup handled by real local llama (note shown, or dropped by number guard) while grok key is bad r{r}", ok, ((m or {}).get("text", "")[:140], lt))
            n = mt.nllm(ck, "pam"); s, msgs = mt.chat(ck, "pam", "status of Oak Park"); m = mt.wait_llm(ck, "pam", n, secs=90); lt = mt.last_task(ck, "lookup")
            rec("real", f"lookup handled by real local llama (note shown, or dropped by number guard) r{r}", (m and m["engine"] == "local") or (not m and lt and lt["engine"] == "local" and "numbers" in lt["note"]), ((m or {}).get("text", "")[:140], lt))
            s, msgs = mt.chat(ck, "swe", "where do penguins live"); time.sleep(3); lt = mt.last_task(ck, "general")
            rec("real", f"general with bad cloud key falls back cleanly r{r}", s == 200 and msgs and lt and lt["ok"] is False, lt)
            mt.post(ck, "/api/models/select", {"provider": "local"})
            odelete(TINY); time.sleep(1); rec("real", f"tiny model removed after r{r}", TINY not in tags(), "")
    finally:
        if mt.SRVP[0]: mt.SRVP[0].terminate()
        mp.terminate(); odelete(TINY)
    out = mt.SRC / "modeltest" / f"results-real-{time.strftime('%H%M%S')}.json"; out.write_text(json.dumps(mt.RES, indent=1))
    print(f"{sum(x['ok'] for x in mt.RES)}/{len(mt.RES)} passed -> {out.name}")
    for x in mt.RES:
        if not x["ok"]: print("FAIL", x["name"], x["detail"][:200])
    print("tags now:", tags())
