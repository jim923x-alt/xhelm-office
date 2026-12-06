#!/usr/bin/env python3
"""Mock LLM providers for model-picker tests. Cloud mock on :3390 (OpenAI-compatible + Anthropic /v1/messages),
Ollama mock on :3391 (/api/tags, /api/generate, /api/pull). Control: POST /_mode {"mode": ...}, GET /_log, POST /_clear."""
import json, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
STATE = {"cloud": "ok", "ollama": "ok", "pull": "ok", "log": [], "models": ["llama3.1:8b"]}
L = threading.Lock()
def mk(kind):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, *a): pass
        def js(self, code, obj):
            b = (obj if isinstance(obj, str) else json.dumps(obj)).encode()
            self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            if self.path == "/_log":
                with L: return self.js(200, STATE["log"])
            if kind == "ollama" and self.path == "/api/tags":
                if STATE["ollama"] == "down": return self.js(500, {"error": "down"})
                return self.js(200, {"models": [{"name": m} for m in STATE["models"]]})
            self.js(404, {"error": "nf"})
        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0)); raw = self.rfile.read(n).decode()
            try: body = json.loads(raw)
            except Exception: body = raw
            if self.path == "/_mode":
                with L: STATE.update({k: v for k, v in body.items()})
                return self.js(200, {"ok": True})
            if self.path == "/_clear":
                with L: STATE["log"].clear()
                return self.js(200, {"ok": True})
            with L: STATE["log"].append({"srv": kind, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body, "t": time.time()})
            if kind == "ollama":
                if self.path == "/api/generate":
                    m = STATE["ollama"]
                    if m == "timeout": time.sleep(8)
                    if m == "500": return self.js(500, {"error": "boom"})
                    p = body.get("prompt", "")
                    if "You route requests" in p:
                        return self.js(200, {"response": '["pam"]' if "zebrafish" in p else "[]"})
                    if m == "addnum": return self.js(200, {"response": "That comes to $99,999 after a 42% bump."})
                    return self.js(200, {"response": "MOCK-LOCAL reply from " + body.get("model", "?")})
                if self.path == "/api/pull":
                    mode = STATE["pull"]; name = body.get("model")
                    self.send_response(200); self.send_header("Content-Type", "application/x-ndjson"); self.send_header("Connection", "close"); self.end_headers()
                    def w(o): self.wfile.write((json.dumps(o) + "\n").encode()); self.wfile.flush()
                    try:
                        w({"status": "pulling manifest"})
                        if mode == "error": w({"error": "pull model manifest: file does not exist"}); return
                        steps = 40 if mode == "slow" else 5
                        for i in range(1, steps + 1):
                            time.sleep(0.25); w({"status": "pulling abc123", "digest": "sha256:abc", "total": 1000, "completed": i * 1000 // steps})
                            if mode == "drop" and i == 3: return
                        w({"status": "verifying sha256 digest"}); w({"status": "writing manifest"})
                        with L:
                            if name not in STATE["models"]: STATE["models"].append(name)
                        w({"status": "success"})
                    except Exception: pass
                    self.close_connection = True; return
                return self.js(404, {"error": "nf"})
            # cloud
            m = STATE["cloud"]; hd = {k.lower(): v for k, v in self.headers.items()}
            key = hd.get("x-api-key") or (hd.get("authorization", "")[7:] if hd.get("authorization", "").startswith("Bearer ") else "")
            if "BAD" in key or m == "401": return self.js(401, {"error": {"message": "Incorrect API key provided: " + key}})
            if m == "500": return self.js(500, {"error": {"message": "internal"}})
            if m == "429": return self.js(429, {"error": {"message": "rate limited"}})
            if m == "timeout": time.sleep(8)
            if m == "malformed": return self.js(200, "this is not json {")
            if m == "shape": return self.js(200, {"unexpected": True})
            model = body.get("model")
            if self.path == "/v1/messages":
                p = body["messages"][-1]["content"]
                txt = '["est"]' if "You route requests" in p and "zebrafish" in p else ("[]" if "You route requests" in p else f"MOCK-CLOUD anthropic {model}")
                return self.js(200, {"content": [{"type": "text", "text": txt}]})
            p = body["messages"][-1]["content"]
            txt = '["est"]' if "You route requests" in p and "zebrafish" in p else ("[]" if "You route requests" in p else f"MOCK-CLOUD {self.path} {model}")
            return self.js(200, {"choices": [{"message": {"role": "assistant", "content": txt}}]})
    return H
if __name__ == "__main__":
    a = ThreadingHTTPServer(("127.0.0.1", 3390), mk("cloud")); b = ThreadingHTTPServer(("127.0.0.1", 3391), mk("ollama"))
    threading.Thread(target=b.serve_forever, daemon=True).start(); print("mocks up", flush=True); a.serve_forever()
