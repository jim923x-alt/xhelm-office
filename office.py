"""xHelm Office demo: Grok-Bot-style office layer (SWE, 2026-12-05).
Per-bot tasks (queued / in progress / for review / done), routines (schedule, last run, on/off),
unread counts, and the Chief's hire-a-bot approval cards. Demo data only; persists to data/office.json.
Every action here is SIMULATED: nothing is sent, bought, deleted, or run outside this demo."""
import json, re, time, uuid, threading
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILE = HERE / "data" / "office.json"
LOCK = threading.RLock()
STATUSES = ("queued", "in_progress", "for_review", "done")
PLAN = {"name": "Contractor", "bots_included": 8, "note": "draft pricing, not for sale"}
MAX_HIRES = 12
SECTIONS = ["Chief", "Office", "Estimating", "Field", "Growth", "Hired"]
BOT_META = {  # section + icon for the three original bots (icons are the animated SVGs in the UI)
    "swe": {"section": "Chief", "job": "Routes every request to the right bot, watches systems, hires new bots with your OK."},
    "pam": {"section": "Office", "job": "Job board, schedules, budgets and next steps on every project."},
    "est": {"section": "Estimating", "job": "Bid board, due dates, takeoff progress and quick pricing math."},
}
ANTI = ["No sending email, texts or messages", "No money, payments or purchases", "No deleting files or records", "Nothing goes live without your OK"]
TEMPLATES = [  # (match words, name, icon, section, job)
    (["permit", "permits", "inspection", "inspections"], "Permit Tracker", "📋", "Office", "Track permit applications, inspection dates and expirations on every job."),
    (["safety", "osha", "toolbox", "incident"], "Safety Officer", "🦺", "Field", "Plan weekly toolbox talks, track safety certs, and log incidents."),
    (["invoice", "invoices", "billing", "collections", "receivable", "receivables", "payment", "payments"], "Billing Clerk", "🧾", "Office", "Draft progress invoices, track who owes what, and flag late payments. Never moves money."),
    (["dispatch", "dispatcher", "service", "route", "routes"], "Dispatcher", "🚐", "Field", "Plan service calls and crew routes, and keep the dispatch board current."),
    (["warranty", "callback", "callbacks"], "Warranty Desk", "🛠️", "Field", "Log warranty callbacks, track them to closed, and remind the crew."),
    (["inventory", "stock", "van", "vans", "restock", "reorder"], "Inventory Keeper", "📦", "Field", "Track shop and van stock, and flag what needs reordering."),
    (["marketing", "social", "posts", "website", "reviews"], "Marketing Helper", "📣", "Growth", "Draft social posts and review replies for you to approve."),
    (["timesheet", "timesheets", "payroll", "certification", "certifications", "onboarding", "paperwork"], "Crew Admin", "🗂️", "Office", "Track timesheets, certifications and new-hire paperwork."),
    (["lead", "leads", "invite", "invites", "planroom"], "Bid Scout", "🔎", "Estimating", "Find new bid invites and sort them by fit for the Estimator."),
]
STOPW = set("a an the and or to for of on in at is are be it this that with from me my our we i please new bot bots assistant specialist agent helper hire hiring "
            "create make add build set up spin need want get can you could would who will which handle handles track tracks manage manages watch do does help "
            "keep keeps look after care".split())
HIRE_RE = re.compile(r"\b(hire|recruit)\b|\b(create|make|add|build|spin up|set up|need|want)\b[^.?!]{0,40}\b(bot|assistant|specialist|agent)\b", re.I)
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .&'\-]{0,29}$")

D = {"tasks": [], "routines": [], "hires": [], "read": {}}

def _day(n): return (datetime.now() + timedelta(days=n)).strftime("%b %-d")
def _t(bot, title, detail, due, status, overdue=False, sim=False):
    return {"id": uuid.uuid4().hex[:8], "bot": bot, "title": title, "detail": detail, "due": due, "status": status,
            "overdue": overdue, "simulated": sim, "t": time.time(), "updated": time.time()}
def _r(bot, name, sched, run, on=True, last_h=None):
    return {"id": uuid.uuid4().hex[:8], "bot": bot, "name": name, "schedule": sched, "run": run, "on": on,
            "last_run": (time.time() - last_h * 3600) if last_h is not None else None, "last_result": "Ran on schedule (simulated)" if last_h is not None else None}

def seed():
    T = [
        _t("swe", "Watch disk space", "Disk is 88% used on the demo server. Tracking it daily.", _day(2), "in_progress", sim=True),
        _t("swe", "Draft fix: login page timeout", "Change is written up for review. Nothing deployed.", _day(1), "for_review", sim=True),
        _t("swe", "Review new lessons", "Turn repeated misses into skill proposals for you to approve.", _day(3), "queued"),
        _t("swe", "Nightly backup check", "Backup ran at 2:30 AM CT and checked out.", _day(0), "done", sim=True),
        _t("pam", "Confirm fixture delivery", "Call supplier to lock the Thursday delivery window for Office Refit.", _day(2), "in_progress"),
        _t("pam", "Book rough-in inspection", "Schedule city inspection for Clinic Addition rough-in.", _day(4), "queued"),
        _t("pam", "Final walk prep", "Punch list checklist for Retail Shell is drafted. Needs your OK before it goes to the owner.", _day(1), "for_review"),
        _t("pam", "Kickoff agenda", "Draft agenda for the Cafe Remodel kickoff meeting is ready to review.", _day(3), "for_review"),
        _t("pam", "Chase change order", "Follow up with the owner on the pending owner change order.", _day(-2), "in_progress", overdue=True),
        _t("pam", "Budget check", "Compare spent vs budget on all active jobs and flag anything over 5%.", _day(2), "queued"),
        _t("pam", "Weekly client update", "Friday status note to all active clients. Waiting on photos from the field.", _day(0), "queued"),
        _t("pam", "Update Office Refit schedule", "Moved fixture set to next week.", _day(-1), "done"),
        _t("est", "Finish Fitness Center takeoff", "Complete the remaining 30% of the Fitness Center takeoff.", _day(1), "in_progress"),
        _t("est", "Vendor quotes", "Request material quotes for Daycare Addition.", _day(3), "queued"),
        _t("est", "Start Coffee Bar takeoff", "Count fixtures and run lengths on the Coffee Bar plans.", _day(5), "queued"),
        _t("est", "Review Library invite", "Bid / no-bid write-up for Library Annex is ready for your call.", _day(2), "for_review"),
        _t("est", "Vet Clinic follow-up", "Ask GC A for bid results on Vet Clinic.", _day(-1), "in_progress", overdue=True),
        _t("est", "Log addendum 1, Daycare", "Addendum logged; no plumbing changes.", _day(-1), "done"),
    ]
    R = [
        _r("swe", "Morning system check", "Every day · 7:00 AM CT", "health", True, 5),
        _r("swe", "Lessons review", "After every 5 outcomes, and daily · 5:00 PM CT", "lessons", True, 19),
        _r("swe", "Weekly skills report", "Fridays · 4:00 PM CT", "skills", False, None),
        _r("pam", "Morning job board", "Weekdays · 7:30 AM CT", "job board", True, 4),
        _r("pam", "At-risk job watch", "Every day · 6:00 PM CT", "what's at risk", True, 18),
        _r("pam", "Friday client update draft", "Fridays · 2:00 PM CT", "what's due this week", False, None),
        _r("est", "Bid due-date reminders", "Weekdays · 8:00 AM CT", "open bids", True, 4),
        _r("est", "Takeoff progress roll-up", "Every day · 3:00 PM CT", "takeoff progress", True, 21),
        _r("est", "Material price refresh", "Mondays · 6:00 AM CT", "price refresh", False, None),
    ]
    return {"tasks": T, "routines": R, "hires": [], "read": {}}

def save():
    tmp = FILE.with_suffix(".tmp"); tmp.write_text(json.dumps(D, indent=1)); tmp.replace(FILE)

def load():
    global D
    FILE.parent.mkdir(parents=True, exist_ok=True)
    try: D = json.loads(FILE.read_text()) if FILE.exists() else seed()
    except Exception: D = seed()
    for k, v in (("tasks", []), ("routines", []), ("hires", []), ("read", {})): D.setdefault(k, v)
    save()

def hired_bots(): return [h for h in D["hires"] if h["status"] == "approved"]

def bot_meta(b):
    if b["id"] in BOT_META: return BOT_META[b["id"]]
    return {"section": b.get("section", "Hired"), "job": b.get("job", "")}

# ---------------- tasks ----------------
def tasks_for(bot): return [t for t in D["tasks"] if t["bot"] == bot]
def counts(bot):
    c = {s: 0 for s in STATUSES}
    for t in tasks_for(bot): c[t["status"]] += 1
    return c
def add_task(bot, title, detail="", status="queued", sim=False):
    title = re.sub(r"\s+", " ", str(title or "")).strip()[:90]
    if not title: return None
    with LOCK:
        t = _t(bot, title, str(detail or "")[:300], _day(3), status, sim=sim); D["tasks"].append(t)
        del D["tasks"][:-300]; save(); return t
def set_task(tid, status):
    if status not in STATUSES: return None
    with LOCK:
        t = next((x for x in D["tasks"] if x["id"] == tid), None)
        if not t: return None
        t["status"] = status; t["updated"] = time.time()
        if status == "done": t["overdue"] = False
        save(); return t

# ---------------- routines ----------------
def routines_for(bot): return [r for r in D["routines"] if r["bot"] == bot]
def toggle_routine(rid, on):
    with LOCK:
        r = next((x for x in D["routines"] if x["id"] == rid), None)
        if not r: return None
        r["on"] = bool(on); save(); return r

# ---------------- unread ----------------
def unread(chats):
    out = {}
    for bot, msgs in chats.items():
        seen = D["read"].get(bot, 0)
        out[bot] = sum(1 for m in msgs[1:] if m.get("who") == "bot" and m.get("t", 0) > seen)
    return out
def mark_read(bot):
    with LOCK: D["read"][bot] = time.time(); save()

# ---------------- hiring ----------------
def hire_intent(q): return bool(HIRE_RE.search(q or ""))

def draft_hire(q, n_bots):
    ql = (q or "").lower(); words = re.findall(r"[a-z]+", ql)
    tpl = next((t for t in TEMPLATES if any(w in words for w in t[0])), None)
    m = re.search(r"\b(?:to|for|that|who|which)\b\s+(.{3,120})$", q.strip(), re.I)
    phrase = re.sub(r"[.?!]+$", "", m.group(1)).strip() if m else ""
    sig = [w for w in re.findall(r"[a-z]+", phrase.lower() or ql) if w not in STOPW and len(w) > 3]
    if tpl:
        name, icon, section, job = tpl[1], tpl[2], tpl[3], tpl[4]; kws = [w for w in tpl[0] if w.isalpha()][:4]
    else:
        base = " ".join(w.capitalize() for w in sig[:2]) or "Helper"
        name, icon, section = (base + " Bot")[:30], "🤖", "Hired"
        job = (phrase[:1].upper() + phrase[1:] + ".") if phrase else "Handle requests the other bots can't place yet."
        kws = []
    kws = list(dict.fromkeys(kws + sig))[:6]
    h = {"id": "h" + uuid.uuid4().hex[:7], "status": "pending", "name": name, "icon": icon, "section": section, "job": job[:200],
         "anti_jobs": ANTI, "reports_to": "SWE (Chief)", "tools": "None. Sandboxed trial: no email, money, or file tools.",
         "keywords": kws, "request": q[:300], "created": time.time(), "decided": None,
         "plan": f"Would use {n_bots + 1} of {PLAN['bots_included']} bots on the {PLAN['name']} plan ({PLAN['note']})."}
    with LOCK:
        D["hires"].append(h)
        pend = [x for x in D["hires"] if x["status"] == "pending"]
        for x in pend[:-20]: x["status"] = "expired"
        save()
    return h

def decide_hire(hid, approve, edits, n_bots, taken_names):
    """Returns (hire, error). Only a human click in the UI calls this."""
    with LOCK:
        h = next((x for x in D["hires"] if x["id"] == hid), None)
        if not h: return None, "not found"
        if h["status"] != "pending": return None, f"already {h['status']}"
        if not approve:
            h["status"] = "declined"; h["decided"] = time.time(); save(); return h, None
        name = str((edits or {}).get("name") or h["name"]).strip()
        job = re.sub(r"\s+", " ", str((edits or {}).get("job") or h["job"])).strip()[:200]
        sec = str((edits or {}).get("section") or h["section"])
        if not NAME_RE.match(name): return None, "Name must be 1-30 letters, numbers or spaces."
        if name.lower() in {n.lower() for n in taken_names}: return None, f"There's already a bot named {name}."
        if not job: return None, "Give the bot a one-line job."
        if sec not in SECTIONS or sec == "Chief": sec = "Hired"
        if n_bots >= PLAN["bots_included"]: return None, f"The {PLAN['name']} plan includes {PLAN['bots_included']} bots. Pause one or upgrade (demo)."
        if len(hired_bots()) >= MAX_HIRES: return None, "Demo limit reached."
        h.update(status="approved", name=name, job=job, section=sec, decided=time.time(), bot_id="b" + h["id"][1:])
        D["tasks"] += [_t(h["bot_id"], "Read my job description", job, _day(0), "done"),
                       _t(h["bot_id"], "First-week check-in with SWE", "Report what I handled and what I couldn't.", _day(7), "queued")]
        D["routines"].append(_r(h["bot_id"], "Daily summary to SWE", "Every day · 4:30 PM CT", "summary", True, None))
        save(); return h, None

def bot_from_hire(h):
    return {"id": h["bot_id"], "name": h["name"], "role": "Trial bot · sandboxed", "state": "online", "hired": True, "icon": h["icon"],
            "section": h["section"], "job": h["job"], "blurb": h["job"], "skills": [h["name"] + " duties"],
            "hello": f"Hi, I'm {h['name']}. You approved me as a sandboxed trial bot. My one job: {h['job']} "
                     "I report to SWE. In this demo I can't send, buy, or delete anything; requests I get go on my task list as Queued."}

def hired_reply(bot_id, q):
    h = next((x for x in hired_bots() if x["bot_id"] == bot_id), None)
    if not h: return "I'm not set up yet."
    ql = q.lower()
    if re.search(r"\b(your job|what do you do|who are you|help|hello|hi)\b", ql):
        return f"I'm {h['name']}, a sandboxed trial bot. My one job: {h['job']} I report to SWE. Ask me for something in that lane and I'll queue it (simulated)."
    if re.search(r"\b(my tasks|task list|show .*tasks|what's queued|status)\b", ql):
        c = counts(bot_id)
        return f"My task list: {c['queued']} queued, {c['in_progress']} in progress, {c['for_review']} for review, {c['done']} done. Open the Tasks tab on the right for details."
    q = re.sub(r"^\s*add:\s*", "", q, flags=re.I)
    add_task(bot_id, q, "Came in by chat. Trial bot: logged only (simulated).", "queued", sim=True)
    return (f"Got it. That fits my job ({h['job'].rstrip('.')}). DEMO / SIMULATED: I'm a sandboxed trial bot, so I've added "
            f"\u201c{q[:80]}\u201d to my task list as Queued instead of acting on it.")
