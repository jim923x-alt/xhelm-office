#!/usr/bin/env python3
"""CDP screenshots of the live demo. Never prints cookies or passcodes."""
import json, os, time, base64, socket, ssl, hashlib, struct, urllib.request, pathlib, subprocess, signal, sys

ROOT = pathlib.Path(__file__).resolve().parent
COOKIE_PATH = pathlib.Path(os.environ.get("LIVE_COOKIE", ROOT / ".live-cookie.json"))
OUT = pathlib.Path(os.environ.get("LIVE_SHOTS_OUT", ROOT / "screenshots-live"))
OUT.mkdir(exist_ok=True)
PORT = 9333
CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
PROFILE = os.environ.get("CHROME_PROFILE", str(ROOT / ".chrome-live-shots"))
BASE = os.environ.get("DEMO_URL", "https://demo.xhelm.ai")

class CDP:
    def __init__(self, url):
        # url is like ws://127.0.0.1:9333/devtools/browser/...
        assert url.startswith("ws://")
        rest = url[len("ws://"):]
        hostport, _, path = rest.partition("/")
        host, _, port = hostport.partition(":")
        port = int(port or 80)
        path = "/" + path
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {hostport}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.s = socket.create_connection((host, port), timeout=30)
        self.s.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.s.recv(4096)
            if not chunk: raise RuntimeError("CDP handshake closed")
            buf += chunk
        head, _, rest = buf.partition(b"\r\n\r\n")
        if b"101" not in head.split(b"\r\n", 1)[0]:
            raise RuntimeError("CDP handshake failed: " + head.split(b"\r\n",1)[0].decode(errors="replace"))
        self._buf = rest
        self._id = 0
        self.s.settimeout(30)

    def _send(self, payload):
        data = payload if isinstance(payload, bytes) else payload.encode()
        # client frames must be masked
        mask = os.urandom(4)
        n = len(data)
        hdr = b"\x81"
        if n < 126:
            hdr += bytes([n | 0x80])
        elif n < 65536:
            hdr += bytes([126 | 0x80]) + struct.pack("!H", n)
        else:
            hdr += bytes([127 | 0x80]) + struct.pack("!Q", n)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.s.sendall(hdr + mask + masked)

    def _recv_frame(self):
        def readn(n):
            while len(self._buf) < n:
                chunk = self.s.recv(max(4096, n - len(self._buf)))
                if not chunk: raise RuntimeError("CDP closed")
                self._buf += chunk
            out, self._buf = self._buf[:n], self._buf[n:]
            return out
        hdr = readn(2)
        b1, b2 = hdr[0], hdr[1]
        opcode = b1 & 0x0F
        masked = b2 & 0x80
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack("!H", readn(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", readn(8))[0]
        mask = readn(4) if masked else None
        data = readn(n)
        if mask:
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        if opcode == 0x8:
            return None
        if opcode == 0x1:
            return data.decode()
        if opcode == 0x2:
            return data
        return data

    def call(self, method, **params):
        self._id += 1
        mid = self._id
        self._send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            raw = self._recv_frame()
            if raw is None:
                raise RuntimeError(f"CDP closed during {method}")
            if isinstance(raw, bytes):
                continue
            msg = json.loads(raw)
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def close(self):
        try: self.s.close()
        except Exception: pass

def wait_port(port, tries=30):
    for _ in range(tries):
        try:
            s = socket.create_connection(("127.0.0.1", port), timeout=1)
            s.close()
            return True
        except OSError:
            time.sleep(0.2)
    return False

def main():
    cookie = json.loads(COOKIE_PATH.read_text())
    if pathlib.Path(PROFILE).exists():
        # leftover profile
        import shutil
        shutil.rmtree(PROFILE, ignore_errors=True)
    proc = subprocess.Popen([
        CHROME, "--headless=new", f"--remote-debugging-port={PORT}",
        f"--user-data-dir={PROFILE}", "--disable-gpu", "--window-size=1440,900",
        "--no-first-run", "--no-default-browser-check", "--hide-scrollbars",
        "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not wait_port(PORT):
            raise SystemExit("Chrome debug port did not open")
        ver = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=5).read())
        ws = ver["webSocketDebuggerUrl"]
        browser = CDP(ws)
        # new page
        tgt = browser.call("Target.createTarget", url="about:blank")
        target_id = tgt["targetId"]
        # attach
        sess = browser.call("Target.attachToTarget", targetId=target_id, flatten=True)
        session_id = sess["sessionId"]

        # Use flattened protocol by wrapping with sessionId
        class Page:
            def __init__(self, br, sid):
                self.br = br
                self.sid = sid
            def call(self, method, **params):
                self.br._id += 1
                mid = self.br._id
                self.br._send(json.dumps({"id": mid, "method": method, "params": params or {}, "sessionId": self.sid}))
                while True:
                    raw = self.br._recv_frame()
                    if raw is None:
                        raise RuntimeError(f"CDP closed during {method}")
                    if isinstance(raw, bytes):
                        continue
                    msg = json.loads(raw)
                    if msg.get("id") == mid:
                        if "error" in msg:
                            raise RuntimeError(f"{method}: {msg['error']}")
                        return msg.get("result", {})
        page = Page(browser, session_id)
        page.call("Page.enable")
        page.call("Network.enable")
        page.call("Runtime.enable")
        page.call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
        page.call("Network.setCookie",
                  name=cookie["name"], value=cookie["value"],
                  domain=cookie.get("domain", "demo.xhelm.ai"),
                  path=cookie.get("path", "/"),
                  httpOnly=True, secure=True, sameSite="Lax")

        def goto(url, wait=1.2):
            page.call("Page.navigate", url=url)
            # wait for load
            time.sleep(0.3)
            # wait until document ready
            for _ in range(40):
                ev = page.call("Runtime.evaluate", expression="document.readyState", returnByValue=True)
                if ev.get("result", {}).get("value") == "complete":
                    break
                time.sleep(0.15)
            time.sleep(wait)

        def text():
            ev = page.call("Runtime.evaluate", expression="document.body ? document.body.innerText : ''", returnByValue=True)
            return ev.get("result", {}).get("value") or ""

        def snap(name, full=False):
            if full:
                ev = page.call("Runtime.evaluate", expression="Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)", returnByValue=True)
                h = int(ev.get("result", {}).get("value") or 900)
                h = max(900, min(h, 12000))
                page.call("Emulation.setDeviceMetricsOverride", width=1440, height=h, deviceScaleFactor=1, mobile=False)
                time.sleep(0.3)
            res = page.call("Page.captureScreenshot", format="png", fromSurface=True, captureBeyondViewport=bool(full))
            data = base64.b64decode(res["data"])
            path = OUT / f"live-{name}.png"
            path.write_bytes(data)
            print("wrote", path.name, len(data))
            if full:
                page.call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)

        def js(expr):
            return page.call("Runtime.evaluate", expression=expr, returnByValue=True).get("result", {}).get("value")

        # App
        goto(BASE + "/", wait=2.0)
        t = text()
        if "enter the demo passcode" in t.lower():
            raise SystemExit("LOGIN GATE; cookie not accepted")
        snap("app-sidebar-chat")

        goto(BASE + "/?tab=tasks", wait=2.0)
        snap("app-tasks")

        goto(BASE + "/?tab=routines", wait=2.0)
        snap("app-routines")

        goto(BASE + "/?bot=swe", wait=2.0)
        js("""(() => { const el = document.querySelector('.hire'); if (el) el.scrollIntoView({block:'center'}); return !!el; })()""")
        time.sleep(0.4)
        has = js("!!document.querySelector('.hire')")
        print("hire-card-visible", has)
        snap("app-hire-card")

        goto(BASE + "/?view=learn", wait=2.0)
        snap("app-learning")
        goto(BASE + "/?view=skills", wait=2.0)
        snap("app-skills")
        goto(BASE + "/?view=model", wait=2.5)
        snap("app-model")

        goto(BASE + "/welcome", wait=2.0)
        t = text()
        if "Pricing coming soon" not in t:
            raise SystemExit("welcome missing Pricing coming soon")
        if "bookkeeping" in t.lower() or "$79" in t:
            raise SystemExit("welcome still has old pricing or bookkeeping")
        snap("welcome-hero")
        snap("welcome-full", full=True)
        for sel, name in [("#what","welcome-what"),("#features","welcome-features"),
                          ("#safety","welcome-safety"),("#consult","welcome-consult"),
                          ("#built","welcome-built"),("#pricing","welcome-pricing")]:
            js(f"document.querySelector('{sel}') && document.querySelector('{sel}').scrollIntoView({{block:'start'}})")
            time.sleep(0.4)
            snap(name)

        browser.close()
        print("done")
    finally:
        try:
            proc.send_signal(signal.SIGTERM)
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        import shutil
        shutil.rmtree(PROFILE, ignore_errors=True)

if __name__ == "__main__":
    main()
