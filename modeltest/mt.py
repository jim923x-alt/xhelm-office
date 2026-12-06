#!/usr/bin/env python3
"""Model-picker test harness. Runs against an isolated copy of the demo (/tmp/xhd-test, port 3331) wired to local mocks.
Never prints the passcode or any key. Usage: mt.py [runs]"""
import http.client, json, os, re, secrets, shutil, stat, subprocess, sys, time
from pathlib import Path
SRC = Path(__file__).resolve().parent.parent
T = Path("/tmp/xhd-test"); MKD = Path("/tmp/xhd-test-mk"); PORT = 3331
PASS = (SRC / ".passcode").read_text().strip()
RES = []; KEYS_SEEN = []
def rec(cat, name, ok, detail=""):
    d = str(detail)
    for k in KEYS_SEEN + [PASS]: d = d.replace(k, "[K]")
    RES.append({"cat": cat, "name": name, "ok": bool(ok), "detail": d[:300]})
def req(method, path, body=None, ck=None, port=PORT, timeout=30):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout); hd = {}
    if ck: hd["Cookie"] = ck
    if body is not None and not isinstance(body, (str, bytes)): body = json.dumps(body); hd["Content-Type"] = "application/json"
    try:
        c.request(method, path, body=body, headers=hd); r = c.getresponse(); b = r.read().decode("utf-8", "replace")
        return r.status, dict(r.getheaders()), b
    except Exception as e: return None, {}, f"EXC {type(e).__name__}"
    finally: c.close()
def J(b):
    try: return json.loads(b)
    except Exception: return {}
def mock(path, body=None, port=3390):
    return J(req("POST" if body is not None else "GET", path, body, port=port)[2])
ENV = {"PORT": str(PORT), "BIND": "127.0.0.1", "XHD_SECRETS_DIR": str(T / "secrets"), "XHD_MASTER_KEY_FILE": str(MKD / "master.key"),
       "XHD_TEST_BASE_URL": "http://127.0.0.1:3390", "CHIEF_OLLAMA_URL": "http://127.0.0.1:3391", "XHD_LLM_TIMEOUT": "3",
       "XHD_EXTRA_MODELS": "tinymock:1=0.1,hugemock:1=900"}
SRVP = [None]
def start():
    if SRVP[0]: SRVP[0].terminate(); SRVP[0].wait()
    env = dict(os.environ, **ENV, DEMO_PASSCODE=PASS)
    SRVP[0] = subprocess.Popen(["/opt/homebrew/bin/python3", "server.py"], cwd=T, env=env, stdout=open(T / "test.log", "a"), stderr=subprocess.STDOUT)
    for _ in range(60):
        time.sleep(0.2)
        if req("GET", "/healthz")[0] == 200: return True
    return False
def setup():
    if T.exists(): shutil.rmtree(T)
    if MKD.exists(): shutil.rmtree(MKD)
    T.mkdir(); [shutil.copy2(SRC / f, T / f) for f in ("server.py", "chief.py", "llm.py", "index.html")]
    shutil.copytree(SRC / "backups" / "data.bak-20261124-modelpick", T / "data")
    return start()
def login():
    s, h, b = req("POST", "/login", "code=" + PASS); return h.get("Set-Cookie", "").split(";")[0]
def models(ck): return J(req("GET", "/api/models", ck=ck)[2])
def post(ck, path, body): s, h, b = req("POST", path, body, ck=ck); return s, J(b), b
def chat(ck, bot, text):
    s, h, b = req("POST", "/api/chat", {"bot": bot, "text": text}, ck=ck); return s, J(b).get("messages", [])
def chats(ck): return J(req("GET", "/api/state", ck=ck)[2]).get("chats", {})
def wait_llm(ck, bot, n_before, secs=8):
    for _ in range(int(secs / 0.25)):
        c = chats(ck).get(bot, []); x = [m for m in c if m.get("kind") == "llm"]
        if len(x) > n_before: return x[-1]
        time.sleep(0.25)
    return None
def nllm(ck, bot): return len([m for m in chats(ck).get(bot, []) if m.get("kind") == "llm"])
def last_task(ck, task):
    tl = models(ck).get("tasklog", [])
    return next((x for x in tl if x["task"] == task), None)
def noleak(text): return all(k not in text for k in KEYS_SEEN) and PASS not in text and "Traceback" not in text
EXP = {"grok": "/v1/chat/completions", "gemini": "/v1beta/openai/chat/completions", "openai": "/v1/chat/completions",
       "anthropic": "/v1/messages", "groq": "/openai/v1/chat/completions"}
CLOUD = list(EXP)
def newkey(pid, bad=False):
    k = f"xhdtest{'BAD' if bad else ''}-{pid}-{secrets.token_hex(12)}"; KEYS_SEEN.append(k); return k

def t_auth(run):
    for m, p in [("GET", "/api/models")] + [("POST", "/api/models/" + x) for x in ("select", "key", "test", "task", "local", "pull", "pull/cancel")]:
        for ck in (None, "xhd_pass=forged" + "0" * 20):
            s, h, b = req(m, p, {"provider": "grok", "key": "x" * 20} if m == "POST" else None, ck=ck)
            rec("auth", f"{m} {p} {'no cookie' if not ck else 'forged'} -> 401 r{run}", s == 401, s)

def t_providers(ck, run):
    for pid in CLOUD:
        key = newkey(pid); model = f"mymodel-{pid}-{run}"
        mock("/_mode", {"cloud": "ok"}); mock("/_clear", {})
        s, d, b = post(ck, "/api/models/key", {"provider": pid, "key": key})
        p = next((x for x in d.get("providers", []) if x["id"] == pid), {})
        rec("provider", f"{pid} save key ok r{run}", s == 200 and p.get("has_key"), s)
        rec("provider", f"{pid} only last4 shown r{run}", p.get("key_last4") == key[-4:] and key not in b, p.get("key_last4") == key[-4:])
        s, d, b = post(ck, "/api/models/select", {"provider": pid, "model": model})
        rec("provider", f"{pid} select r{run}", s == 200 and d.get("selected") == pid, s)
        s, d, b = post(ck, "/api/models/test", {"provider": pid})
        rec("provider", f"{pid} test connection ok r{run}", s == 200 and d.get("ok") is True and noleak(b), d.get("message"))
        lg = mock("/_log"); last = lg[-1] if lg else {}
        rec("provider", f"{pid} correct path r{run}", last.get("path") == EXP[pid], last.get("path"))
        hd = last.get("headers", {})
        if pid == "anthropic":
            ok = hd.get("x-api-key") == key and hd.get("anthropic-version") == "2023-06-01" and "authorization" not in hd
        else:
            ok = hd.get("authorization") == "Bearer " + key and "x-api-key" not in hd
        rec("provider", f"{pid} correct auth header r{run}", ok, "anthropic x-api-key" if pid == "anthropic" else "bearer")
        bd = last.get("body", {})
        rec("provider", f"{pid} model name in body r{run}", isinstance(bd, dict) and bd.get("model") == model, bd.get("model") if isinstance(bd, dict) else bd)
        okb = isinstance(bd, dict) and isinstance(bd.get("messages"), list) and bd["messages"][-1]["role"] == "user" and \
              (("max_completion_tokens" in bd) if pid == "openai" else ("max_tokens" in bd))
        rec("provider", f"{pid} body shape r{run}", okb, list(bd) if isinstance(bd, dict) else bd)
        kf = (T / "secrets" / "keys.enc.json").read_text()
        rec("crypto", f"{pid} plaintext key not in stored file r{run}", key not in kf and key[8:] not in kf and pid in json.loads(kf), "")
    for f, want in [(T / "secrets" / "keys.enc.json", 0o600), (T / "secrets" / "settings.json", 0o600), (MKD / "master.key", 0o600), (T / "secrets", 0o700), (MKD, 0o700)]:
        rec("crypto", f"mode {oct(want)} on {f.name} r{run}", stat.S_IMODE(f.stat().st_mode) == want, oct(stat.S_IMODE(f.stat().st_mode)))
    blob = subprocess.run(["grep", "-rlF", KEYS_SEEN[-1], str(T), str(MKD)], capture_output=True, text=True).stdout.strip()
    rec("crypto", f"grep whole test dir finds no plaintext key r{run}", blob == "", "files found" if blob else "")
    s, h, b = req("GET", "/api/models", ck=ck); s2, h2, b2 = req("GET", "/api/state", ck=ck)
    rec("crypto", f"no key in /api/models or /api/state r{run}", noleak(b) and noleak(b2), "")

def t_tasks(ck, run):
    # main = grok with good key; defaults: offline tasks local, general main
    for t, e in (("route", "local"), ("summary", "local"), ("markup", "local"), ("lookup", "local"), ("general", "main")): post(ck, "/api/models/task", {"task": t, "engine": e})
    post(ck, "/api/models/key", {"provider": "grok", "key": newkey("grok")}); post(ck, "/api/models/select", {"provider": "grok", "model": "grok-x"})
    mock("/_mode", {"cloud": "ok", "ollama": "ok"}); mock("/_clear", {}); mock("/_clear", {}, 3391)
    def case(label, bot, text, task, want_engine, want_srv):
        n = nllm(ck, bot); s, msgs = chat(ck, bot, text)
        m = wait_llm(ck, bot, n)
        lg = mock("/_log", port=3391) + mock("/_log")
        hit = any(x["srv"] == want_srv for x in lg)
        rec("tasks", f"{label} -> {want_engine} r{run}", s == 200 and msgs and m and m.get("engine") == want_engine and m.get("task") == task and hit, (s, m and m.get("engine"), hit))
        mock("/_clear", {}); mock("/_clear", {}, 3391)
    case("markup explain", "est", "price 12,000 at 18% markup", "markup", "local", "ollama")
    case("job lookup", "pam", "status of Riverside", "lookup", "local", "ollama")
    case("bid lookup via chief", "swe", "how is the Lakeside bid going", "lookup", "local", "ollama")
    case("general question", "swe", "what is a good name for a boat qq" + str(run), "general", "grok", "cloud")
    # no-guessing guard: a note with invented numbers is dropped, scripted answer stays
    mock("/_mode", {"ollama": "addnum"}, 3391); n = nllm(ck, "est")
    s, msgs = chat(ck, "est", "price 12,000 at 18% markup"); time.sleep(2); lt = last_task(ck, "markup")
    rec("tasks", f"note with invented numbers dropped r{run}", s == 200 and "14,160" in msgs[0]["text"] and nllm(ck, "est") == n and lt and lt["ok"] is False and "numbers" in lt["note"], lt)
    mock("/_mode", {"ollama": "ok"}, 3391)
    # route fallback local: unmatched text -> ollama mock gets the route prompt
    mock("/_clear", {}, 3391); s, msgs = chat(ck, "swe", "zebrafish tank cleaning")
    lg = mock("/_log", port=3391)
    rec("tasks", f"route fallback -> local r{run}", any("You route requests" in str(x["body"]) for x in lg) and any("Pam" in m.get("text", "") for m in msgs), [m.get("text", "")[:40] for m in msgs])
    # route set to main -> cloud
    post(ck, "/api/models/task", {"task": "route", "engine": "main"}); mock("/_clear", {})
    s, msgs = chat(ck, "swe", "zebrafish tank cleaning")
    lg = mock("/_log")
    rec("tasks", f"route fallback set to main -> grok r{run}", any("You route requests" in str(x["body"]) for x in lg) and any("Estimator" in m.get("text", "") for m in msgs), [m.get("text", "")[:40] for m in msgs])
    post(ck, "/api/models/task", {"task": "route", "engine": "local"})
    # summary via local
    mock("/_clear", {}, 3391); s, h, b = req("POST", "/api/review", "{}", ck=ck)
    st = J(req("GET", "/api/state", ck=ck)[2]).get("chief", {})
    rec("tasks", f"summary -> local r{run}", s == 200 and "MOCK-LOCAL" in (st.get("llm_summary") or ""), (s, (st.get("llm_summary") or "")[:60], st.get("llm_err")))
    # 'off' -> scripted only, no model call
    post(ck, "/api/models/task", {"task": "markup", "engine": "off"}); mock("/_clear", {}, 3391); n = nllm(ck, "est")
    s, msgs = chat(ck, "est", "price 5,000 at 10% markup"); time.sleep(1.5)
    rec("tasks", f"markup off -> no model call, scripted answer r{run}", s == 200 and "5,500" in msgs[0]["text"] and nllm(ck, "est") == n and not mock("/_log", port=3391), "")
    post(ck, "/api/models/task", {"task": "markup", "engine": "local"})
    # bad cloud key: offline tasks still local, general fails cleanly
    post(ck, "/api/models/key", {"provider": "grok", "key": newkey("grok", bad=True)})
    for label, reason in (("bad key", "rejected"), ("missing key", "no model")):
        if label == "missing key": post(ck, "/api/models/key", {"provider": "grok", "clear": True})
        n = nllm(ck, "est"); s, msgs = chat(ck, "est", "price 12,000 at 18% markup"); m = wait_llm(ck, "est", n)
        rec("tasks", f"{label}: markup still local r{run}", s == 200 and m and m["engine"] == "local", m and m.get("engine"))
        n = nllm(ck, "pam"); s, msgs = chat(ck, "pam", "status of Harbor Cafe"); m = wait_llm(ck, "pam", n)
        rec("tasks", f"{label}: lookup still local r{run}", s == 200 and m and m["engine"] == "local", m and m.get("engine"))
        s, msgs = chat(ck, "swe", "zebrafish tank cleaning")
        rec("tasks", f"{label}: route fallback (local) still works r{run}", s == 200 and any("Pam" in x.get("text", "") for x in msgs), "")
        n = nllm(ck, "swe"); s, msgs = chat(ck, "swe", "tell me about sailboats " + label); time.sleep(4.5)
        lt = last_task(ck, "general")
        rec("tasks", f"{label}: general falls back cleanly r{run}", s == 200 and msgs and "couldn't match" in msgs[0]["text"] and lt and lt["ok"] is False and nllm(ck, "swe") == n and noleak(json.dumps(lt)), lt)
        post(ck, "/api/models/task", {"task": "route", "engine": "main"})
        s, msgs = chat(ck, "swe", "zebrafish tank cleaning")
        rec("tasks", f"{label}: route=main with {label} falls back to scripted r{run}", s == 200 and msgs and "couldn't match" in msgs[0]["text"], [x.get("text", "")[:40] for x in msgs])
        post(ck, "/api/models/task", {"task": "route", "engine": "local"})
    s, d, b = post(ck, "/api/models/test", {"provider": "grok"})
    rec("tasks", f"missing key test connection says no key r{run}", s == 200 and d.get("ok") is False and "No API key" in d.get("message", ""), d.get("message"))

def t_failures(ck, run):
    post(ck, "/api/models/key", {"provider": "openai", "key": newkey("openai")}); post(ck, "/api/models/select", {"provider": "openai", "model": "gpt-test"})
    want = {"401": "rejected the API key", "500": "having trouble", "429": "rate limit", "timeout": "didn't answer within", "malformed": "isn't valid JSON", "shape": "unexpected shape"}
    for mode, phrase in want.items():
        mock("/_mode", {"cloud": mode}); t0 = time.time()
        s, d, b = post(ck, "/api/models/test", {"provider": "openai"})
        rec("fail", f"cloud {mode} -> clean message r{run}", s == 200 and d.get("ok") is False and phrase in d.get("message", "") and noleak(b) and time.time() - t0 < 10, (d.get("message", "")[:120]))
    bk = newkey("anthropic", bad=True); post(ck, "/api/models/key", {"provider": "anthropic", "key": bk}); mock("/_mode", {"cloud": "ok"})
    s, d, b = post(ck, "/api/models/test", {"provider": "anthropic"})
    rec("fail", f"provider error echoing key is redacted r{run}", d.get("ok") is False and bk not in b and "rejected" in d.get("message", ""), d.get("message", "")[:140])
    mock("/_mode", {"cloud": "500"}); post(ck, "/api/models/task", {"task": "general", "engine": "main"})
    s, msgs = chat(ck, "swe", "cloud down question " + str(run)); time.sleep(1)
    rec("fail", f"chat still answers with provider 500 r{run}", s == 200 and msgs, s)
    mock("/_mode", {"cloud": "ok"})
    for mode, phrase in (("500", "having trouble"), ("timeout", "didn't answer"), ("down", "isn't installed or Ollama isn't running")):
        mock("/_mode", {"ollama": mode}, 3391); time.sleep(0.1)
        if mode == "down": time.sleep(21)  # tag cache is 20s
        s, d, b = post(ck, "/api/models/test", {"provider": "local"})
        rec("fail", f"local {mode} -> clean message r{run}", s == 200 and d.get("ok") is False and phrase in d.get("message", ""), d.get("message", "")[:120])
        s, msgs = chat(ck, "est", "price 1,000 at 10% markup")
        rec("fail", f"local {mode}: scripted answer still works r{run}", s == 200 and "1,100" in msgs[0]["text"], s)
    mock("/_mode", {"ollama": "ok"}, 3391); time.sleep(21)
    s, d, b = post(ck, "/api/models/test", {"provider": "local"})
    rec("fail", f"local recovers r{run}", d.get("ok") is True, d.get("message", "")[:80])
    s, h, b = req("GET", "/healthz"); rec("fail", f"server healthy after failures r{run}", s == 200, s)

def t_inject(ck, run):
    bad_models = ['"; rm -rf /', "<script>alert(1)</script>", "a" * 81, "../../etc/passwd", "", " ", "gpt 4", "m\nx", "${jndi:x}"]
    for i, m in enumerate(bad_models):
        s, d, b = post(ck, "/api/models/select", {"provider": "groq", "model": m})
        rec("inject", f"bad model #{i} rejected or ignored r{run}", (s == 400 or (s == 200 and m.strip() == "")) and "<script>" not in b and noleak(b), (s, b[:80]))
    for i, k in enumerate(["short", "has space inside key", "line\nbreak12345", "x" * 401, "", None, ["list"], {"o": 1}, 12345678901]):
        s, d, b = post(ck, "/api/models/key", {"provider": "groq", "key": k})
        rec("inject", f"bad key #{i} rejected r{run}", s == 400 and "error" in d and noleak(b), (s, b[:80]))
    for body in ({"provider": "evil"}, {"provider": ["grok"]}, {"provider": None}, {"provider": "local", "key": "x" * 20}):
        s, d, b = post(ck, "/api/models/key" if "key" in body else "/api/models/select", body)
        rec("inject", f"bad provider {str(body)[:30]} rejected r{run}", s == 400, s)
    for body in ({"task": "route", "engine": "cloud; drop"}, {"task": "../x", "engine": "local"}, {"task": None}):
        s, d, b = post(ck, "/api/models/task", body); rec("inject", f"bad task {str(body)[:30]} rejected r{run}", s == 400, s)
    for raw in ("[1,2]", "not json", '"str"', "null"):
        s, h, b = req("POST", "/api/models/select", raw, ck=ck); rec("inject", f"non-object JSON {raw} -> 400 r{run}", s == 400, s)
    for body in ({"model": "llama3.1:8b; rm"}, {"model": "notinstalled:1"}):
        s, d, b = post(ck, "/api/models/local", body); rec("inject", f"bad local model {body['model'][:14]} rejected r{run}", s == 400, s)
    s, d, b = post(ck, "/api/models/pull", {"model": "evil/../../x", "confirm": True}); rec("inject", f"pull not in catalog refused r{run}", s == 200 and d.get("ok") is False, d)
    s, h, b = req("GET", "/healthz"); rec("inject", f"server healthy after injection r{run}", s == 200, s)

def t_persist(ck, run):
    k = newkey("gemini"); post(ck, "/api/models/key", {"provider": "gemini", "key": k}); post(ck, "/api/models/select", {"provider": "gemini", "model": "gem-persist"})
    post(ck, "/api/models/task", {"task": "summary", "engine": "main"})
    ok = start(); ck2 = login(); d = models(ck2)
    g = next(x for x in d["providers"] if x["id"] == "gemini")
    rec("persist", f"server restarts r{run}", ok, "")
    rec("persist", f"selection survives restart r{run}", d.get("selected") == "gemini" and g["model"] == "gem-persist", d.get("selected"))
    rec("persist", f"key survives restart (masked) r{run}", g["has_key"] and g["key_last4"] == k[-4:], g["key_last4"] == k[-4:])
    rec("persist", f"task setting survives restart r{run}", next(t for t in d["tasks"] if t["id"] == "summary")["engine"] == "main", "")
    mock("/_mode", {"cloud": "ok"}); mock("/_clear", {})
    s, r, b = post(ck2, "/api/models/test", {"provider": "gemini"}); lg = mock("/_log")
    rec("persist", f"key decrypts after restart (right Bearer sent) r{run}", r.get("ok") and lg and lg[-1]["headers"].get("authorization") == "Bearer " + k, r.get("message", "")[:60])
    post(ck2, "/api/models/task", {"task": "summary", "engine": "local"})
    # tamper
    kf = T / "secrets" / "keys.enc.json"; orig = kf.read_text(); j = json.loads(orig)
    blob = j["gemini"]; mid = len(blob) // 2; j["gemini"] = blob[:mid] + ("A" if blob[mid] != "A" else "B") + blob[mid + 1:]
    kf.write_text(json.dumps(j)); s, r, b = post(ck2, "/api/models/test", {"provider": "gemini"})
    rec("persist", f"tampered key file fails cleanly r{run}", s == 200 and r.get("ok") is False and "integrity" in r.get("message", ""), r.get("message", "")[:100])
    s, h, b = req("GET", "/api/models", ck=ck2); rec("persist", f"status still loads with tampered key r{run}", s == 200, s)
    kf.write_text(orig); os.chmod(kf, 0o600)
    # wrong master key
    mk = MKD / "master.key"; mo = mk.read_bytes(); mk.write_bytes(secrets.token_bytes(32))
    s, r, b = post(ck2, "/api/models/test", {"provider": "gemini"})
    rec("persist", f"wrong master key fails cleanly r{run}", r.get("ok") is False and "integrity" in r.get("message", ""), r.get("message", "")[:80])
    mk.write_bytes(mo)
    # switch back to local
    s, r, b = post(ck2, "/api/models/select", {"provider": "local"}); s2, r2, b2 = post(ck2, "/api/models/test", {"provider": "local"})
    rec("persist", f"switch back to Local works r{run}", r.get("selected") == "local" and r2.get("ok") is True and "MOCK-LOCAL" in r2.get("message", ""), r2.get("message", "")[:60])
    st = J(req("GET", "/api/state", ck=ck2)[2]); rec("persist", f"header engine says Local r{run}", "Local" in st["chief"]["engine"], st["chief"]["engine"])
    return ck2

def wait_pull(ck, states=("done", "error", "cancelled"), secs=20):
    for _ in range(int(secs / 0.25)):
        p = models(ck)["pull"]
        if p["state"] in states: return p
        time.sleep(0.25)
    return models(ck)["pull"]
def t_pull(ck, run):
    mock("/_mode", {"models": ["llama3.1:8b"], "pull": "ok", "ollama": "ok"}, 3391); time.sleep(21)
    s, d, b = post(ck, "/api/models/pull", {"model": "tinymock:1"})
    rec("pull", f"pull asks for confirm first with size/RAM/disk r{run}", d.get("needs_confirm") and "GB" in d.get("message", "") and "memory" in d.get("message", ""), d.get("message", "")[:120])
    s, d, b = post(ck, "/api/models/pull", {"model": "tinymock:1", "confirm": True}); rec("pull", f"pull starts r{run}", d.get("ok"), d)
    s, d2, b = post(ck, "/api/models/pull", {"model": "llama3.2:1b", "confirm": True}); rec("pull", f"second pull while running refused r{run}", d2.get("ok") is False and "Already" in d2.get("message", ""), d2)
    time.sleep(0.6); mid = models(ck)["pull"]; rec("pull", f"progress reported r{run}", mid["state"] == "running" and 0 < mid["pct"] < 100, (mid["state"], mid["pct"]))
    p = wait_pull(ck); rec("pull", f"pull completes + installed r{run}", p["state"] == "done" and "tinymock:1" in models(ck)["local"]["installed"], p)
    s, d, b = post(ck, "/api/models/pull", {"model": "tinymock:1", "confirm": True}); rec("pull", f"already installed refused r{run}", d.get("ok") is False and "already installed" in d.get("message", ""), d)
    s, d, b = post(ck, "/api/models/local", {"model": "tinymock:1"}); rec("pull", f"use downloaded model r{run}", s == 200 and d["local"]["model"] == "tinymock:1", s)
    mock("/_clear", {}, 3391); s, r, b = post(ck, "/api/models/test", {"provider": "local"}); lg = mock("/_log", port=3391)
    rec("pull", f"local calls now use downloaded model r{run}", r.get("ok") and lg and lg[-1]["body"].get("model") == "tinymock:1", r.get("message", "")[:60])
    post(ck, "/api/models/local", {"model": "llama3.1:8b"})
    s, d, b = post(ck, "/api/models/pull", {"model": "hugemock:1", "confirm": True}); rec("pull", f"too-big model refused (RAM) r{run}", d.get("ok") is False and "memory" in d.get("message", ""), d.get("message", "")[:100])
    for mode, want in (("error", "error"), ("drop", "error")):
        mock("/_mode", {"pull": mode}, 3391); s, d, b = post(ck, "/api/models/pull", {"model": "llama3.2:1b", "confirm": True}); p = wait_pull(ck)
        rec("pull", f"pull {mode} -> clean failure r{run}", d.get("ok") and p["state"] == want and p.get("error"), (p["state"], p.get("error")))
    mock("/_mode", {"pull": "slow"}, 3391); post(ck, "/api/models/pull", {"model": "llama3.2:3b", "confirm": True}); time.sleep(1.2)
    s, d, b = post(ck, "/api/models/pull/cancel", {}); p = wait_pull(ck, secs=8)
    rec("pull", f"cancel stops download r{run}", d.get("ok") and p["state"] == "cancelled" and "llama3.2:3b" not in models(ck)["local"]["installed"], p["state"])
    s, d, b = post(ck, "/api/models/pull/cancel", {}); rec("pull", f"cancel when idle is clean r{run}", s == 200 and d.get("ok") is False, d)
    mock("/_mode", {"ollama": "down"}, 3391); time.sleep(0.1)
    s, d, b = post(ck, "/api/models/pull", {"model": "llama3.2:1b", "confirm": True}); rec("pull", f"ollama down -> pull refused cleanly r{run}", d.get("ok") is False and "Ollama isn't running" in d.get("message", ""), d.get("message", "")[:80])
    mock("/_mode", {"ollama": "ok", "pull": "ok", "models": ["llama3.1:8b"]}, 3391)

def t_disk(run):
    sys.path.insert(0, str(SRC)); import llm
    real = llm.machine; real_lm = llm.local_models
    llm.local_models = lambda fresh=False: ["other:1"]
    llm.machine = lambda: {"ram_gb": 16.0, "disk_free_gb": 6.0, "reserve_gb": 5.0}
    r = llm.precheck("llama3.2:3b"); rec("pull", f"low disk refused (unit) r{run}", r["ok"] is False and "Not enough disk" in r["message"], r["message"][:80])
    llm.machine = lambda: {"ram_gb": 8.0, "disk_free_gb": 100.0, "reserve_gb": 5.0}
    r = llm.precheck("llama3.1:8b"); rec("pull", f"8B on 8 GB RAM refused (unit) r{run}", r["ok"] is False and "memory" in r["message"], r["message"][:80])
    llm.machine = lambda: {"ram_gb": 16.0, "disk_free_gb": 100.0, "reserve_gb": 5.0}
    r = llm.precheck("llama3.2:3b"); rec("pull", f"3B on 16 GB allowed (unit) r{run}", r["ok"] is True, r["message"][:80])
    llm.machine = real; llm.local_models = real_lm

if __name__ == "__main__":
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    only = sys.argv[2].split(",") if len(sys.argv) > 2 else None
    mp = subprocess.Popen(["/opt/homebrew/bin/python3", str(SRC / "modeltest" / "mocks.py")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); time.sleep(0.8)
    try:
        assert setup(), "test server didn't start"
        ck = login()
        for r in range(1, runs + 1):
            if not only or "auth" in only: t_auth(r)
            if not only or "providers" in only: t_providers(ck, r)
            if not only or "tasks" in only: t_tasks(ck, r)
            if not only or "fail" in only: t_failures(ck, r)
            if not only or "inject" in only: t_inject(ck, r)
            if not only or "persist" in only: ck = t_persist(ck, r)
            if not only or "pull" in only: t_pull(ck, r)
            if not only or "disk" in only: t_disk(r)
        logtxt = (T / "test.log").read_text()
        rec("logs", "server log has no key or passcode", all(k not in logtxt for k in KEYS_SEEN) and PASS not in logtxt, "")
    finally:
        if SRVP[0]: SRVP[0].terminate()
        mp.terminate()
    out = SRC / "modeltest" / f"results-{time.strftime('%H%M%S')}.json"; out.write_text(json.dumps(RES, indent=1))
    p = sum(x["ok"] for x in RES); print(f"{p}/{len(RES)} passed -> {out.name}")
    from collections import defaultdict
    f = defaultdict(list)
    for x in RES:
        if not x["ok"]: f[re.sub(r" r\d+$", "", x["name"])].append(x["detail"])
    for k, v in f.items(): print(f"FAIL x{len(v)}: [{k}] {v[0][:220]}")
