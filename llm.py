"""Model picker for the xHelm Office demo: providers, encrypted API keys, per-task engine routing, local model downloads.

Stdlib only (uses `cryptography` Fernet automatically if it is installed).

Where secrets live
  * Master key: ~/.config/xhelm-demo/master.key  (32 random bytes, file mode 600, dir 700). Outside the demo folder, so a copy
    or git commit of the demo never carries it. Override with XHD_MASTER_KEY_FILE.
  * Encrypted API keys: <demo>/secrets/keys.enc.json (mode 600, dir 700, gitignored, never served: the web server only serves
    index.html). Override dir with XHD_SECRETS_DIR.
  * Non-secret settings (selected provider, model names, task engines): <demo>/secrets/settings.json (mode 600).

How keys are encrypted
  * If `cryptography` is importable: Fernet (AES-128-CBC + HMAC-SHA256), tag "f1:".
  * Otherwise (default, stdlib only): "x1:" = encrypt-then-MAC built from HMAC-SHA256 only.
      enc_key = HMAC(master, "xhd-enc-v1"), mac_key = HMAC(master, "xhd-mac-v1")
      nonce = 16 random bytes; keystream block i = HMAC(enc_key, nonce || i) (HMAC as a PRF in counter mode)
      ct = plaintext XOR keystream; tag = HMAC(mac_key, "x1" || provider || nonce || ct)
    The tag is checked in constant time before decrypting, and binds each ciphertext to its provider name.
  * Keys are never sent back to the browser (only the last 4 characters), never logged, and redacted from error text.
"""
import base64, hashlib, hmac, json, os, re, secrets, shutil, threading, time, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SECRETS = Path(os.environ.get("XHD_SECRETS_DIR", str(HERE / "secrets")))
MASTER = Path(os.environ.get("XHD_MASTER_KEY_FILE", str(Path.home() / ".config" / "xhelm-demo" / "master.key")))
KEYS = SECRETS / "keys.enc.json"; SETTINGS = SECRETS / "settings.json"
LOCAL_URL = os.environ.get("CHIEF_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
DEFAULT_LOCAL = os.environ.get("CHIEF_OLLAMA_MODEL", "llama3.1:8b")
TEST_BASE = os.environ.get("XHD_TEST_BASE_URL", "").rstrip("/")   # TESTS ONLY: send every cloud call to a local mock server
TIMEOUT = float(os.environ.get("XHD_LLM_TIMEOUT", "25"))
LOCK = threading.RLock()

PROVIDERS = {
    "local":     {"label": "Local (Ollama on this computer)", "kind": "ollama", "url": LOCAL_URL + "/api/generate", "model": DEFAULT_LOCAL, "key": False},
    "grok":      {"label": "Grok (xAI)", "kind": "openai", "url": "https://api.x.ai/v1/chat/completions", "model": "grok-4", "key": True, "key_hint": "xAI API key from console.x.ai"},
    "gemini":    {"label": "Gemini (Google)", "kind": "openai", "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "model": "gemini-2.5-flash", "key": True, "key_hint": "Gemini API key from aistudio.google.com"},
    "openai":    {"label": "OpenAI (ChatGPT)", "kind": "openai", "url": "https://api.openai.com/v1/chat/completions", "model": "gpt-4o-mini", "key": True, "key_hint": "OpenAI API key from platform.openai.com"},
    "anthropic": {"label": "Anthropic (Claude)", "kind": "anthropic", "url": "https://api.anthropic.com/v1/messages", "model": "claude-sonnet-4-5", "key": True, "key_hint": "Anthropic API key from console.anthropic.com"},
    "groq":      {"label": "Groq", "kind": "openai", "url": "https://api.groq.com/openai/v1/chat/completions", "model": "llama-3.3-70b-versatile", "key": True, "key_hint": "Groq API key from console.groq.com"},
}
# Tasks the Chief can hand to a model. "local" = always the local model (works offline), "main" = the provider picked above,
# "off" = scripted only. Defaults keep everything that doesn't need the internet on the local model.
TASKS = {
    "route":   {"label": "Routing fallback (when no keyword rule matches)", "default": "local", "offline": True},
    "summary": {"label": "Learning summary (what keeps failing)", "default": "local", "offline": True},
    "markup":  {"label": "Markup math, plain-words note (numbers always come from code)", "default": "local", "offline": True},
    "lookup":  {"label": "Job / bid lookups, plain-words note (facts always come from demo data)", "default": "local", "offline": True},
    "general": {"label": "Open questions no bot handles", "default": "main", "offline": False},
}
ENGINES = ("local", "main", "off")
CATALOG = [  # Llama models offered for download (sizes from the Ollama library)
    {"name": "llama3.2:1b", "label": "Llama 3.2 1B (smallest, fastest)", "gb": 1.3},
    {"name": "llama3.2:3b", "label": "Llama 3.2 3B (good small all-rounder)", "gb": 2.0},
    {"name": "llama3.1:8b", "label": "Llama 3.1 8B (best answers, needs ~8 GB RAM free)", "gb": 4.9},
]
for _x in filter(None, os.environ.get("XHD_EXTRA_MODELS", "").split(",")):  # TESTS ONLY, e.g. "smollm2:135m=0.27"
    _n, _, _g = _x.partition("="); CATALOG.append({"name": _n.strip(), "label": _n.strip() + " (test model)", "gb": float(_g or 0.5)})
DISK_RESERVE_GB = 5.0
MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/\-]{0,79}$")
KEY_RE = re.compile(r"^[\x21-\x7e]{8,400}$")

class LLMError(Exception):
    pass

# ---------------- crypto ----------------
try:
    from cryptography.fernet import Fernet  # type: ignore
except Exception:
    Fernet = None
CRYPTO = "fernet (AES-128-CBC + HMAC-SHA256)" if Fernet else "stdlib encrypt-then-MAC (HMAC-SHA256 counter-mode keystream + HMAC-SHA256 tag)"

def _private_dir(d):
    d.mkdir(parents=True, exist_ok=True); os.chmod(d, 0o700)
def _write_private(path, data):
    _private_dir(path.parent)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f: f.write(data if isinstance(data, bytes) else data.encode())
    os.chmod(tmp, 0o600); os.replace(tmp, path)
def _master():
    with LOCK:
        if not MASTER.exists(): _write_private(MASTER, secrets.token_bytes(32))
        os.chmod(MASTER, 0o600)
        k = MASTER.read_bytes()
        if len(k) != 32: raise LLMError("Master key file is damaged; remove it and re-enter your API keys.")
        return k
def _stream(k, nonce, n):
    out = b""; i = 0
    while len(out) < n: out += hmac.new(k, nonce + i.to_bytes(8, "big"), hashlib.sha256).digest(); i += 1
    return out[:n]
def encrypt(provider, plain):
    m = _master()
    if Fernet: return "f1:" + Fernet(base64.urlsafe_b64encode(m)).encrypt(plain.encode()).decode()
    ek = hmac.new(m, b"xhd-enc-v1", hashlib.sha256).digest(); mk = hmac.new(m, b"xhd-mac-v1", hashlib.sha256).digest()
    nonce = secrets.token_bytes(16); pt = plain.encode()
    ct = bytes(a ^ b for a, b in zip(pt, _stream(ek, nonce, len(pt))))
    tag = hmac.new(mk, b"x1" + provider.encode() + nonce + ct, hashlib.sha256).digest()
    return "x1:" + base64.urlsafe_b64encode(nonce + ct + tag).decode()
def decrypt(provider, blob):
    m = _master()
    if blob.startswith("f1:"):
        if not Fernet: raise LLMError("This key was saved with a library that isn't installed here; re-enter the key.")
        try: return Fernet(base64.urlsafe_b64encode(m)).decrypt(blob[3:].encode()).decode()
        except Exception: raise LLMError("Saved key could not be unlocked; re-enter the key.")
    if not blob.startswith("x1:"): raise LLMError("Saved key is in an unknown format; re-enter the key.")
    try: raw = base64.urlsafe_b64decode(blob[3:].encode())
    except Exception: raise LLMError("Saved key is damaged; re-enter the key.")
    if len(raw) < 48: raise LLMError("Saved key is damaged; re-enter the key.")
    nonce, ct, tag = raw[:16], raw[16:-32], raw[-32:]
    ek = hmac.new(m, b"xhd-enc-v1", hashlib.sha256).digest(); mk = hmac.new(m, b"xhd-mac-v1", hashlib.sha256).digest()
    if not hmac.compare_digest(tag, hmac.new(mk, b"x1" + provider.encode() + nonce + ct, hashlib.sha256).digest()):
        raise LLMError("Saved key failed its integrity check (wrong master key or tampered file); re-enter the key.")
    return bytes(a ^ b for a, b in zip(ct, _stream(ek, nonce, len(ct)))).decode()

# ---------------- storage ----------------
def _load_json(p, default):
    try: return json.loads(p.read_text())
    except Exception: return default
def _keys(): return _load_json(KEYS, {})
def settings():
    s = _load_json(SETTINGS, {})
    if not isinstance(s, dict): s = {}
    s.setdefault("provider", "local"); s.setdefault("models", {}); s.setdefault("tasks", {})
    if s["provider"] not in PROVIDERS: s["provider"] = "local"
    for t, d in TASKS.items():
        if s["tasks"].get(t) not in ENGINES: s["tasks"][t] = d["default"]
    return s
def _save_settings(s): _write_private(SETTINGS, json.dumps(s, indent=1))
def model_of(pid, s=None):
    s = s or settings(); m = s["models"].get(pid)
    return m if isinstance(m, str) and MODEL_RE.match(m) else PROVIDERS[pid]["model"]

def _get_key(pid):
    blob = _keys().get(pid)
    return decrypt(pid, blob) if blob else None
def _all_plain_keys():
    out = []
    for pid, blob in _keys().items():
        try: out.append(decrypt(pid, blob))
        except Exception: pass
    return out
def redact(text, extra=()):
    t = str(text)
    for k in list(extra) + _all_plain_keys():
        if k and len(k) >= 4: t = t.replace(k, "[redacted]")
    t = re.sub(r"(sk-[A-Za-z0-9_\-]{6,}|xai-[A-Za-z0-9_\-]{6,}|gsk_[A-Za-z0-9_\-]{6,}|AIza[A-Za-z0-9_\-]{10,})", "[redacted]", t)
    return re.sub(r"(?i)(bearer\s+|x-api-key[\"':=\s]+|key=)[^\s\"'&,]+", r"\1[redacted]", t)

LAST = {}   # provider -> {"ok": bool, "msg": str, "at": float}
def _note(pid, ok, msg): LAST[pid] = {"ok": ok, "msg": msg[:240], "at": time.time()}

def set_provider(pid, model=None):
    if pid not in PROVIDERS: raise LLMError("Unknown provider.")
    if model is not None:
        if not isinstance(model, str): raise LLMError("Model name must be text.")
        model = model.strip()
        if not MODEL_RE.match(model): raise LLMError("Model name can only use letters, numbers and . : / - _ (up to 80 characters).")
    with LOCK:
        s = settings(); s["provider"] = pid
        if model: s["models"][pid] = model
        _save_settings(s)
    return status()
def set_key(pid, key):
    if pid not in PROVIDERS or not PROVIDERS[pid]["key"]: raise LLMError("That provider doesn't use an API key.")
    if key is not None and not isinstance(key, str): raise LLMError("The API key must be text.")
    key = (key or "").strip()
    if not key: raise LLMError("Paste an API key first.")
    if not KEY_RE.match(key): raise LLMError("That doesn't look like an API key (8-400 characters, no spaces).")
    with LOCK:
        k = _keys(); k[pid] = encrypt(pid, key); _write_private(KEYS, json.dumps(k, indent=1))
    LAST.pop(pid, None)
    return status()
def clear_key(pid):
    with LOCK:
        k = _keys()
        if pid in k: del k[pid]; _write_private(KEYS, json.dumps(k, indent=1))
    LAST.pop(pid, None)
    return status()
def set_task(task, engine):
    if task not in TASKS: raise LLMError("Unknown task.")
    if engine not in ENGINES: raise LLMError("Engine must be local, main or off.")
    with LOCK:
        s = settings(); s["tasks"][task] = engine; _save_settings(s)
    return status()

# ---------------- local (Ollama) ----------------
_tags = {"t": 0, "names": None}
def local_models(fresh=False):
    if not fresh and time.time() - _tags["t"] < 20 and _tags["names"] is not None: return _tags["names"]
    names = None
    try:
        tags = json.loads(urllib.request.urlopen(LOCAL_URL + "/api/tags", timeout=2).read())
        names = [m.get("name", "") for m in tags.get("models", [])]
    except Exception: pass
    _tags.update(t=time.time(), names=names); return names
def _installed(name, names):
    return bool(names) and any(n == name or n == name + ":latest" or (":" not in name and n.startswith(name + ":")) for n in names)
def local_ok(): return _installed(model_of("local"), local_models())

# ---------------- calls ----------------
def _url(pid):
    u = PROVIDERS[pid]["url"]
    if pid != "local" and TEST_BASE:
        from urllib.parse import urlsplit
        return TEST_BASE + urlsplit(u).path
    return u
def _req(url, body, headers, timeout, secret=None):
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode(), headers), timeout=timeout)
        raw = r.read(2_000_000)
    except urllib.error.HTTPError as e:
        try: detail = e.read(4000).decode("utf-8", "replace")
        except Exception: detail = ""
        try:
            j = json.loads(detail); j = j[0] if isinstance(j, list) and j else j
            err = j.get("error") if isinstance(j, dict) else None
            detail = (err.get("message") if isinstance(err, dict) else err) or (j.get("message") if isinstance(j, dict) else "") or ""
        except Exception: detail = ""
        detail = redact(str(detail)[:160], [secret] if secret else [])
        code = e.code
        if code in (401, 403): msg = f"The provider rejected the API key (HTTP {code}). Check the key, or that it's allowed to use this model."
        elif code == 404: msg = "The provider doesn't know that model name (HTTP 404). Check the model name."
        elif code == 429: msg = "The provider says you're over the rate limit or out of credit (HTTP 429)."
        elif code >= 500: msg = f"The provider is having trouble right now (HTTP {code}). Try again later."
        else: msg = f"The provider refused the request (HTTP {code})."
        raise LLMError(msg + (f" Provider said: {detail}" if detail else ""))
    except (TimeoutError, OSError) as e:
        if "timed out" in str(e).lower() or isinstance(e, TimeoutError):
            raise LLMError(f"The model didn't answer within {timeout:g} seconds.")
        raise LLMError("Couldn't reach the model server (network or server down).")
    except Exception:
        raise LLMError("The call to the model failed unexpectedly.")
    try: return json.loads(raw)
    except Exception: raise LLMError("The model sent back something that isn't valid JSON.")

def call(pid, prompt, timeout=None, max_tokens=300, system=None):
    """Return text from provider pid. Raises LLMError with a clean, key-free message."""
    timeout = timeout or TIMEOUT
    if pid not in PROVIDERS: raise LLMError("Unknown provider.")
    p = PROVIDERS[pid]; model = model_of(pid)
    try:
        if p["kind"] == "ollama":
            if not local_ok(): raise LLMError(f"The local model {model} isn't installed or Ollama isn't running.")
            body = {"model": model, "prompt": (system + "\n\n" if system else "") + prompt, "stream": False, "options": {"temperature": 0.1, "num_predict": max_tokens}}
            j = _req(_url(pid), body, {"Content-Type": "application/json"}, timeout)
            out = j.get("response") if isinstance(j, dict) else None
        else:
            try: key = _get_key(pid)
            except LLMError: raise
            if not key: raise LLMError(f"No API key saved for {p['label']}. Open Model settings and paste one.")
            msgs = [{"role": "user", "content": prompt}]
            if p["kind"] == "anthropic":
                body = {"model": model, "max_tokens": max_tokens, "messages": msgs}
                if system: body["system"] = system
                hd = {"Content-Type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"}
                j = _req(_url(pid), body, hd, timeout, key)
                try: out = "".join(c.get("text", "") for c in j["content"] if c.get("type") == "text")
                except Exception: out = None
            else:
                body = {"model": model, "messages": ([{"role": "system", "content": system}] if system else []) + msgs}
                if pid == "openai": body["max_completion_tokens"] = max_tokens
                else: body["max_tokens"] = max_tokens; body["temperature"] = 0.1
                hd = {"Content-Type": "application/json", "Authorization": "Bearer " + key}
                j = _req(_url(pid), body, hd, timeout, key)
                try: out = j["choices"][0]["message"]["content"]
                except Exception: out = None
        if not isinstance(out, str) or not out.strip(): raise LLMError("The model's reply was empty or in an unexpected shape.")
        _note(pid, True, "OK"); return out.strip()
    except LLMError as e:
        _note(pid, False, redact(str(e))); raise LLMError(redact(str(e)))

def engine_for(task):
    """Which provider id a task uses right now, or None when it's off / unavailable."""
    s = settings(); e = s["tasks"].get(task, TASKS[task]["default"])
    if e == "off": return None
    pid = "local" if e == "local" else s["provider"]
    if pid == "local": return "local" if local_ok() else None
    return pid if _keys().get(pid) else None
def run_task(task, prompt, timeout=None, max_tokens=300, system=None):
    """Returns (text, provider_id). Raises LLMError when the task is off, unavailable, or the call failed."""
    pid = engine_for(task)
    if not pid: raise LLMError("No model available for this task.")
    return call(pid, prompt, timeout, max_tokens, system), pid
def label(pid): return f"{PROVIDERS[pid]['label'].split(' (')[0]} · {model_of(pid)}"

def test_connection(pid):
    t0 = time.time()
    try:
        out = call(pid, "Reply with the single word OK.", timeout=min(TIMEOUT, 20), max_tokens=8)
        return {"ok": True, "message": f"Connected to {label(pid)} in {time.time()-t0:.1f}s. It replied: {redact(out)[:40]}"}
    except LLMError as e:
        return {"ok": False, "message": str(e) + " The Chief will keep using scripted rules for anything sent here."}

# ---------------- downloads (Ollama /api/pull) ----------------
PULL = {"state": "idle", "model": None, "pct": 0, "status": "", "error": None, "cancel": False, "done_bytes": 0, "total_bytes": 0, "t": 0}
def machine():
    try: ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30  # GiB, matches "16 GB" on a Mac
    except Exception: ram = 0
    try: free = shutil.disk_usage(str(Path.home())).free / 1e9
    except Exception: free = 0
    return {"ram_gb": round(ram, 1), "disk_free_gb": round(free, 1), "reserve_gb": DISK_RESERVE_GB}
def precheck(name):
    c = next((x for x in CATALOG if x["name"] == name), None)
    if not c: return {"ok": False, "message": "Pick a model from the list."}
    m = machine(); names = local_models(fresh=True)
    if names is None: return {"ok": False, "message": "Ollama isn't running on this computer, so nothing can be downloaded. Install it from ollama.com first."}
    if _installed(name, names): return {"ok": False, "installed": True, "message": f"{name} is already installed."}
    need_ram = c["gb"] * 1.6
    if m["ram_gb"] and need_ram > m["ram_gb"] * 0.75:
        return {"ok": False, "message": f"{name} needs about {need_ram:.0f} GB of memory to run; this computer has {m['ram_gb']:.0f} GB. Pick a smaller model."}
    if m["disk_free_gb"] - c["gb"] < DISK_RESERVE_GB:
        return {"ok": False, "message": f"Not enough disk: {name} is {c['gb']} GB and only {m['disk_free_gb']} GB is free (keeping {DISK_RESERVE_GB:g} GB spare)."}
    return {"ok": True, "message": f"{name} is a {c['gb']} GB download from ollama.com. It will use about {need_ram:.0f} GB of this computer's {m['ram_gb']:.0f} GB memory while answering. "
                                   f"Disk free now: {m['disk_free_gb']} GB; after: about {m['disk_free_gb']-c['gb']:.1f} GB."}
def _pull_worker(name):
    try:
        r = urllib.request.urlopen(urllib.request.Request(LOCAL_URL + "/api/pull", json.dumps({"model": name, "stream": True}).encode(),
                                                          {"Content-Type": "application/json"}), timeout=60)
        _RESP[0] = r
        with r:
            for line in r:
                if PULL["cancel"]:
                    PULL.update(state="cancelled", status="Cancelled. Partly downloaded pieces stay in Ollama's cache and resume next time."); return
                try: j = json.loads(line)
                except Exception: continue
                if j.get("error"):
                    PULL.update(state="error", error=redact(str(j["error"]))[:200], status="Download failed"); return
                st = str(j.get("status", ""))[:80]; tot = j.get("total") or 0; done = j.get("completed") or 0
                if tot: PULL.update(pct=round(100 * done / tot, 1), done_bytes=done, total_bytes=tot)
                PULL.update(status=st, t=time.time())
                if st == "success":
                    local_models(fresh=True)
                    if _installed(name, _tags["names"]): PULL.update(state="done", pct=100, status=f"{name} installed."); return
                    PULL.update(state="error", error="Ollama said success but the model isn't listed.", status="Download failed"); return
        if PULL["cancel"]: PULL.update(state="cancelled", status="Cancelled."); return
        PULL.update(state="error", error="The download stopped before it finished.", status="Download failed")
    except Exception as e:
        if PULL["cancel"]: PULL.update(state="cancelled", status="Cancelled."); return
        PULL.update(state="error", error="Couldn't talk to Ollama: " + type(e).__name__, status="Download failed")
def start_pull(name, confirm):
    with LOCK:
        if PULL["state"] == "running": return {"ok": False, "message": f"Already downloading {PULL['model']}."}
        pc = precheck(name)
        if not pc["ok"]: return pc
        if confirm is not True: return {"ok": False, "needs_confirm": True, "message": pc["message"]}
        PULL.update(state="running", model=name, pct=0, status="starting", error=None, cancel=False, done_bytes=0, total_bytes=0, t=time.time())
        threading.Thread(target=_pull_worker, args=(name,), daemon=True).start()
        return {"ok": True, "message": f"Downloading {name}…"}
_RESP = [None]
def cancel_pull():
    if PULL["state"] != "running": return {"ok": False, "message": "Nothing is downloading."}
    PULL["cancel"] = True
    try:
        if _RESP[0]: _RESP[0].close()   # closing the stream makes Ollama stop the pull
    except Exception: pass
    return {"ok": True, "message": "Cancelling…"}
def set_local_model(name):
    name = str(name or "").strip()
    if not MODEL_RE.match(name): raise LLMError("Bad model name.")
    if not _installed(name, local_models(fresh=True)): raise LLMError(f"{name} isn't installed yet. Download it first.")
    with LOCK:
        s = settings(); s["models"]["local"] = name; _save_settings(s)
    return status()

def status():
    s = settings(); k = _keys(); names = local_models()
    provs = []
    for pid, p in PROVIDERS.items():
        last4 = None
        if pid in k:
            try: last4 = _get_key(pid)[-4:]
            except Exception: last4 = "????"
        provs.append({"id": pid, "label": p["label"], "needs_key": p["key"], "key_hint": p.get("key_hint", ""), "default_model": p["model"],
                      "model": model_of(pid, s), "has_key": pid in k, "key_last4": last4, "last": LAST.get(pid)})
    tasks = []
    for t, d in TASKS.items():
        pid = engine_for(t)
        tasks.append({"id": t, "label": d["label"], "offline": d["offline"], "engine": s["tasks"][t],
                      "uses": label(pid) if pid else "scripted rules (no model available)"})
    pull = {k2: v for k2, v in PULL.items() if k2 != "cancel"}
    return {"selected": s["provider"], "providers": provs, "tasks": tasks, "crypto": CRYPTO,
            "local": {"running": names is not None, "installed": names or [], "model": model_of("local", s), "ready": local_ok()},
            "catalog": [dict(c, installed=_installed(c["name"], names)) for c in CATALOG], "machine": machine(), "pull": pull,
            "test_mode": bool(TEST_BASE)}
