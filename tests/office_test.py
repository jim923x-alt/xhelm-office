#!/usr/bin/env python3
"""New API checks for the Grok-Bot-style office layer (tasks, routines, unread, hire cards). Never prints the passcode.
Usage: office_test.py <demo_dir> [runs] [port]"""
import http.client, json, sys, time, re
from pathlib import Path
HERE = Path(sys.argv[1]); RUNS = int(sys.argv[2]) if len(sys.argv) > 2 else 3; PORT = int(sys.argv[3]) if len(sys.argv) > 3 else 3330
PASS = (HERE / ".passcode").read_text().strip(); RES = []
def rec(name, ok, d=""): RES.append({"name": name, "ok": bool(ok), "detail": str(d)[:300]})
def req(m, p, body=None, ck=None):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20); h = {}
    if ck: h["Cookie"] = ck
    if body is not None and not isinstance(body, str): body = json.dumps(body); h["Content-Type"] = "application/json"
    elif isinstance(body, str): h["Content-Type"] = "application/x-www-form-urlencoded" if p == "/login" else "application/json"
    c.request(m, p, body=body, headers=h); r = c.getresponse(); b = r.read().decode("utf-8", "replace"); hd = dict(r.getheaders()); c.close(); return r.status, hd, b
def J(b):
    try: return json.loads(b)
    except Exception: return None
s, h, _ = req("POST", "/login", "code=" + PASS); CK = h.get("Set-Cookie", "").split(";")[0]
def st(): return J(req("GET", "/api/state", ck=CK)[2])
def chat(bot, text): s, _, b = req("POST", "/api/chat", {"bot": bot, "text": text}, CK); return s, (J(b) or {}).get("messages", [])
def noleak(b): return "Traceback" not in b and PASS not in b

for r in range(1, RUNS + 1):
    # gate: every new route needs the cookie
    for m, p in [("POST", "/api/office/read"), ("POST", "/api/office/task"), ("POST", "/api/office/task/add"), ("POST", "/api/office/routine"),
                 ("POST", "/api/office/routine/run"), ("POST", "/api/office/hire")]:
        s, _, b = req(m, p, {"bot": "swe"}); rec(f"gate {p} unauth 401 r{r}", s == 401, s)
    for p in ["/welcome", "/classic", "/app"]:
        s, _, b = req("GET", p); rec(f"gate GET {p} unauth shows login r{r}", s == 200 and "name=code" in b and "thread" not in b, s)
    for p in ["/static/xhelm-logo.png", "/static/../server.py", "/static/.passcode", "/static/%2e%2e/server.py", "/static/", "/static/server.py"]:
        s, _, b = req("GET", p); rec(f"gate GET {p} unauth no file r{r}", s in (200, 401) and ("name=code" in b or s == 401), s)
    # authed pages
    for p, mark in [("/", 'id="thread"'), ("/app", 'id="thread"'), ("/classic", 'id="tabs"'), ("/index.html", 'id="tabs"'), ("/welcome", "xHelm")]:
        s, _, b = req("GET", p, ck=CK); rec(f"page {p} serves r{r}", s == 200 and mark in b, s)
    s, h, b = req("GET", "/static/xhelm-logo.png", ck=CK); rec(f"logo png served r{r}", s == 200 and h.get("Content-Type") == "image/png", s)
    for p in ["/static/../server.py", "/static/.passcode", "/static/%2e%2e/server.py", "/static/server.py", "/static/a/b.png", "/static/X.PNG", "/static/"]:
        s, _, b = req("GET", p, ck=CK); rec(f"static traversal {p} 404 r{r}", s == 404 and noleak(b), s)
    S = st(); O = S["office"]
    rec(f"office state present r{r}", O and {"bots", "sections", "tasks", "routines", "hires", "unread", "plan"} <= set(O), list(O or {}))
    rec(f"every bot has section+job r{r}", all(b["section"] in O["sections"] and b["job"] for b in O["bots"]), "")
    rec(f"SWE in Chief section r{r}", next(b for b in O["bots"] if b["id"] == "swe")["section"] == "Chief", "")
    rec(f"task statuses valid r{r}", all(t["status"] in ("queued", "in_progress", "for_review", "done") for t in O["tasks"]), "")
    pam = next(b for b in O["bots"] if b["id"] == "pam")["counts"]; est = next(b for b in O["bots"] if b["id"] == "est")["counts"]
    rec(f"Pam 7 open bot tasks match old count r{r}", pam["queued"] + pam["in_progress"] + pam["for_review"] == 7 or r > 1, pam)
    rec(f"Estimator 5 open r{r}", est["queued"] + est["in_progress"] + est["for_review"] == 5 or r > 1, est)
    rec(f"routines have schedule/on r{r}", all(isinstance(x["on"], bool) and x["schedule"] for x in O["routines"]) and len(O["routines"]) >= 9, len(O["routines"]))
    # tasks: move, add, bad input
    t = next(x for x in O["tasks"] if x["bot"] == "pam" and x["status"] == "for_review")
    s, _, b = req("POST", "/api/office/task", {"id": t["id"], "status": "done"}, CK); rec(f"approve review task -> done r{r}", s == 200 and J(b)["task"]["status"] == "done", s)
    s, _, b = req("POST", "/api/office/task", {"id": t["id"], "status": "for_review"}, CK); rec(f"move back to for_review r{r}", s == 200, s)
    for bad in [{"id": t["id"], "status": "nope"}, {"id": "zzz", "status": "done"}, {"id": 5, "status": "done"}, {"status": "done"}, {"id": t["id"], "status": ["done"]}]:
        s, _, b = req("POST", "/api/office/task", bad, CK); rec(f"bad task move {str(bad)[:40]} 400 r{r}", s == 400 and noleak(b), s)
    s, _, b = req("POST", "/api/office/task/add", {"bot": "est", "title": "  <img src=x onerror=alert(1)> check addenda  "}, CK)
    nt = (J(b) or {}).get("task", {}); rec(f"add task queued r{r}", s == 200 and nt.get("status") == "queued" and nt.get("title", "").startswith("<img"), s)
    for bad in [{"bot": "est", "title": "   "}, {"bot": "nobody", "title": "x"}, {"bot": "est"}, {"bot": ["est"], "title": "x"}, {"bot": "est", "title": 7}]:
        s, _, b = req("POST", "/api/office/task/add", bad, CK); rec(f"bad add {str(bad)[:40]} 400 r{r}", s == 400, s)
    s, _, b = req("POST", "/api/office/task/add", {"bot": "est", "title": "x" * 5000}, CK); rec(f"long title clipped to 90 r{r}", s == 200 and len(J(b)["task"]["title"]) == 90, s)
    for bad in ["{bad", "[]", "null", '"x"']:
        s, _, b = req("POST", "/api/office/task", bad, CK); rec(f"malformed json {bad} 400 r{r}", s == 400 and noleak(b), s)
    # routines
    ro = next(x for x in st()["office"]["routines"] if x["bot"] == "pam")
    s, _, b = req("POST", "/api/office/routine", {"id": ro["id"], "on": False}, CK); rec(f"routine off r{r}", s == 200 and J(b)["routine"]["on"] is False, s)
    s, _, b = req("POST", "/api/office/routine", {"id": ro["id"], "on": True}, CK); rec(f"routine on r{r}", s == 200 and J(b)["routine"]["on"] is True, s)
    for bad in [{"id": ro["id"], "on": "yes"}, {"id": ro["id"]}, {"id": "zzz", "on": True}, {"id": ro["id"], "on": 1}]:
        s, _, b = req("POST", "/api/office/routine", bad, CK); rec(f"bad routine toggle {str(bad)[:40]} 400 r{r}", s == 400, s)
    req("POST", "/api/office/read", {"bot": "pam"}, CK)
    s, _, b = req("POST", "/api/office/routine/run", {"id": ro["id"]}, CK); m = (J(b) or {}).get("message", {})
    rec(f"run now posts routine msg r{r}", s == 200 and m.get("kind") == "routine" and "simulated" in m.get("text", "") and m.get("from") == "pam", m.get("text", "")[:80])
    S2 = st(); rec(f"routine msg in Pam chat r{r}", S2["chats"]["pam"][-1].get("kind") == "routine", "")
    rec(f"routine last_run set r{r}", next(x for x in S2["office"]["routines"] if x["id"] == ro["id"])["last_run"] > time.time() - 30, "")
    rec(f"unread pam >= 1 after routine r{r}", S2["office"]["unread"]["pam"] >= 1, S2["office"]["unread"])
    s, _, b = req("POST", "/api/office/read", {"bot": "pam"}, CK); rec(f"mark read ok r{r}", s == 200 and st()["office"]["unread"]["pam"] == 0, s)
    s, _, b = req("POST", "/api/office/read", {"bot": "<script>"}, CK); rec(f"read bad bot 400 r{r}", s == 400, s)
    swer = next(x for x in S2["office"]["routines"] if x["bot"] == "swe" and x["run"] == "health")
    s, _, b = req("POST", "/api/office/routine/run", {"id": swer["id"]}, CK); rec(f"SWE health routine simulated text r{r}", s == 200 and "simulated" in J(b)["message"]["text"], s)
    s, _, b = req("POST", "/api/office/routine/run", {"id": "nope"}, CK); rec(f"run unknown routine 400 r{r}", s == 400, s)
    # hire flow
    nonce = ["permits", "safety", "invoices"][(r - 1) % 3]
    s, msgs = chat("swe", f"Hire a bot to handle {nonce} for us")
    hm = next((x for x in msgs if x.get("kind") == "hire"), None)
    rec(f"hire intent makes card r{r}", s == 200 and hm and "Nothing is created until you approve" in hm["text"], [x.get("kind") for x in msgs])
    S3 = st(); H = next(x for x in S3["office"]["hires"] if x["id"] == hm["hire"])
    rec(f"draft is pending with anti-jobs and no tools r{r}", H["status"] == "pending" and len(H["anti_jobs"]) == 4 and H["tools"].startswith("None"), H["status"])
    rec(f"draft does not add a bot r{r}", [b["id"] for b in S3["bots"]] == [b["id"] for b in S["bots"]], "")
    s, _, b = req("POST", "/api/office/hire", {"id": H["id"], "approve": True, "edits": {"name": "<script>x"}}, CK); rec(f"bad name rejected r{r}", s == 400 and "Name" in b, b[:80])
    s, _, b = req("POST", "/api/office/hire", {"id": H["id"], "approve": True, "edits": {"name": "pam"}}, CK); rec(f"duplicate name rejected r{r}", s == 400 and "already" in b, b[:80])
    s, _, b = req("POST", "/api/office/hire", {"id": H["id"], "approve": "true"}, CK)
    rec(f"approve must be boolean true (string = decline) r{r}", s == 200 and J(b)["hire"]["status"] == "declined", b[:80])
    s, _, b = req("POST", "/api/office/hire", {"id": H["id"], "approve": True}, CK); rec(f"decided card can't be re-decided 409 r{r}", s == 409, s)
    s, msgs = chat("swe", f"We need a new bot for {nonce} paperwork"); hm = next((x for x in msgs if x.get("kind") == "hire"), None)
    rec(f"second phrasing makes card r{r}", bool(hm), [x.get("kind") for x in msgs])
    nm = f"Trial {nonce.title()} {r}"
    s, _, b = req("POST", "/api/office/hire", {"id": hm["hire"], "approve": True, "edits": {"name": nm, "job": f"Keep {nonce} on track.", "section": "Chief"}}, CK)
    H2 = (J(b) or {}).get("hire", {}); rec(f"approve with edits hires r{r}", s == 200 and H2.get("status") == "approved" and H2.get("name") == nm, b[:120])
    rec(f"Chief section not allowed for hires r{r}", H2.get("section") == "Hired", H2.get("section"))
    S4 = st(); nb = next((x for x in S4["bots"] if x["name"] == nm), None)
    rec(f"new bot in roster r{r}", nb and nb.get("hired") and nb["id"] in S4["chats"], "")
    rec(f"new bot has tasks+routine r{r}", len([t for t in S4["office"]["tasks"] if t["bot"] == nb["id"]]) == 2 and any(x["bot"] == nb["id"] for x in S4["office"]["routines"]), "")
    rec(f"new bot skill in registry, routes to it r{r}", any(sk.get("route_to") == nb["id"] and sk["owner"] == nm for sk in S4["chief"]["skills"]), "")
    rec(f"SWE posted approval note r{r}", S4["chats"]["swe"][-1].get("kind") == "hired" and "Approved by you" in S4["chats"]["swe"][-1]["text"], "")
    s, msgs = chat(nb["id"], f"Please check the {nonce} for Harbor Cafe"); rec(f"hired bot replies simulated + queues task r{r}", s == 200 and "SIMULATED" in msgs[0]["text"], msgs[0]["text"][:60] if msgs else "")
    rec(f"chat added queued task r{r}", any(t["bot"] == nb["id"] and t["status"] == "queued" and "Harbor" in t["title"] for t in st()["office"]["tasks"]), "")
    s, msgs = chat(nb["id"], "what's your job?"); rec(f"hired bot explains job r{r}", s == 200 and "one job" in msgs[0]["text"], "")
    s, msgs = chat("swe", f"Any {nonce} updates?"); rec(f"SWE routes keyword to new hire r{r}", any(m.get("from") == nb["id"] for m in msgs), [m.get("from") for m in msgs])
    s, msgs = chat("swe", "Job board"); rec(f"Pam routing unchanged after hire r{r}", any(m.get("from") == "pam" for m in msgs), "")
    s, msgs = chat("swe", "Open bids"); rec(f"Estimator routing unchanged after hire r{r}", any(m.get("from") == "est" for m in msgs), "")
    for q in ["Status report", "Job board", "What's at risk and which bids are due?", "Order more paper towels", "fix the login bug", "price 12,000 at 18% markup"]:
        s, msgs = chat("swe", q); rec(f"non-hire prompt '{q[:24]}' makes no card r{r}", s == 200 and not any(m.get("kind") == "hire" for m in msgs), "")
    for bad in [{"id": "nope", "approve": True}, {"approve": True}, {"id": ["x"], "approve": True}]:
        s, _, b = req("POST", "/api/office/hire", bad, CK); rec(f"bad hire id {str(bad)[:30]} 404 r{r}", s == 404 and noleak(b), s)
    s, _, b = req("GET", "/api/state", ck=CK); rec(f"state still valid json no leak r{r}", s == 200 and J(b) and noleak(b), s)
# cap: plan allows 8 bots
S = st(); n = len(S["bots"]); made = 0; capped = False
for i in range(10):
    s, msgs = chat("swe", f"hire a bot for zeta{i} work"); hm = next((x for x in msgs if x.get("kind") == "hire"), None)
    s, _, b = req("POST", "/api/office/hire", {"id": hm["hire"], "approve": True, "edits": {"name": f"Cap Bot {i}"}}, CK)
    if s == 200: made += 1
    elif "plan includes" in b: capped = True; break
rec("plan cap stops at 8 bots", capped and len(st()["bots"]) == 8, (n, made, len(st()["bots"])))
p = sum(x["ok"] for x in RES); print(f"office: {p}/{len(RES)} passed")
from collections import defaultdict
f = defaultdict(list)
for x in RES:
    if not x["ok"]: f[re.sub(r" r\d+$", "", x["name"])].append(x["detail"])
for k, v in f.items(): print(f"FAIL x{len(v)}: [{k}] {v[0][:200]}")
(HERE / "office-results.json").write_text(json.dumps(RES, indent=1))
