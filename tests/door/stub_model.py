"""stub_model — a tiny OpenAI-compatible model INSIDE the throwaway, for the door's chat checks.

A fresh Agent Zero 2.16 container has no chat model, so a send never gets a reply. This file:
- copies STUB_SERVER into the container and starts it on 127.0.0.1:STUB_PORT (standard library only,
  run with Agent Zero's own Python, which door_gate.pick_python() sets in PY);
- points Agent Zero's chat and utility models at it through Agent Zero's own model API, and turns off
  the memory plugin and the update check through Agent Zero's own APIs (no file of Agent Zero is edited);
- switches the reply speed ("fast" about 1.5 s, "slow" about 6 s) with a file the stub reads per request;
- reads back when the stub sent the first character of the reply TEXT (wall clock, inside the container).

door_gate imports the three public functions, so `door.stub_start`, `door.stub_set` and
`door.stub_first_token_at` exist for chat_checks.
"""

from __future__ import annotations

import json
import subprocess
import time

PY = "/opt/venv-a0/bin/python"
STUB_PORT = 18999
STUB_DIR = "/tmp/a0pocket-stub"
CHAT_MODEL = "a0pocket-stub-chat"
UTIL_MODEL = "a0pocket-stub-util"
REPLY_TEXT = ("Door stub reply. This text streams in small parts so a phone sees it grow. "
              "One two three four five six seven eight nine ten eleven twelve thirteen fourteen "
              "fifteen sixteen seventeen eighteen nineteen twenty. End of the door stub reply.")

STUB_SERVER = r'''
import json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(sys.argv[1]); DIR = sys.argv[2]; CHAT = sys.argv[3]; TEXT = sys.argv[4]
SPEED = {"fast": (30, 0.05), "slow": (60, 0.10)}          # (chunks, seconds between chunks)
LOCK = threading.Lock()

def mode():
    try:
        return open(os.path.join(DIR, "mode")).read().strip() or "fast"
    except OSError:
        return "fast"

def seen(req):
    out = []
    for m in req.get("messages") or []:
        c = m.get("content")
        if isinstance(c, list):
            c = " ".join(str(p.get("text", "")) for p in c if isinstance(p, dict))
        out.append(str(c or ""))
    return "\n".join(out)

def reply_for(req):
    text = TEXT * 3 if mode() == "long" else TEXT          # "long": over 300 characters (the preview cap)
    if mode() == "md":                                      # "md": the reply is md.txt in DIR, as it is (a markdown look check)
        try:
            text = open(os.path.join(DIR, "md.txt"), encoding="utf-8").read()
        except OSError:
            pass
    if mode() == "sub":
        sent = seen(req)
        if "DOOR-SUB-DONE" in sent:                         # the top agent, after the sub-agent's answer
            text = "Door main reply after the sub-agent."
        elif "DOOR-SUB-TASK" in sent:                       # the sub-agent itself
            text = "DOOR-SUB-DONE"
        else:                                               # the top agent's first call
            return json.dumps({"tool_name": "call_subordinate",
                               "tool_args": {"message": "DOOR-SUB-TASK", "reset": True}})
    return json.dumps({"tool_name": "response", "tool_args": {"text": text}})

def note(row):
    with LOCK, open(os.path.join(DIR, "turns.jsonl"), "a") as f:
        f.write(json.dumps(row) + "\n")

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path.rstrip("/") in ("/health", "/v1/models"):
            return self._json(200, {"object": "list", "data": [{"id": CHAT, "object": "model"}]})
        self._json(404, {"error": {"message": "not found"}})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        req = json.loads(self.rfile.read(n) or b"{}")
        if not self.path.rstrip("/").endswith("/chat/completions"):
            return self._json(404, {"error": {"message": "not found"}})
        model = str(req.get("model") or "")
        is_chat = model.endswith(CHAT)                      # litellm may send "openai/<name>" or "<name>"
        if is_chat and mode() == "error":                   # a 400 is not retried (models.py _is_transient_litellm_error)
            return self._json(400, {"error": {"message": "door stub error", "type": "invalid_request_error"}})
        # The response tool request Agent Zero accepts as a final answer. tool_name FIRST, so the
        # reply text starts streaming at once.
        content = reply_for(req) if is_chat else "Door chat"
        start = time.time()
        if not req.get("stream"):
            note({"model": model, "stream": False, "t_start": start, "t_first_text": start, "t_end": time.time()})
            return self._json(200, {"id": "stub", "object": "chat.completion", "created": int(start), "model": model,
                                    "choices": [{"index": 0, "finish_reason": "stop",
                                                 "message": {"role": "assistant", "content": content}}],
                                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})
        chunks, gap = SPEED.get(mode(), SPEED["fast"]) if is_chat else (1, 0.0)
        text_at = content.find(TEXT[:16]) if is_chat else 0
        size = max(1, -(-len(content) // chunks))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

        def send(obj):
            data = ("data: " + (obj if isinstance(obj, str) else json.dumps(obj)) + "\n\n").encode()
            self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
            self.wfile.flush()

        first_text = None
        try:
            for i in range(0, len(content), size):
                part = content[i:i + size]
                if first_text is None and i + len(part) > text_at:
                    first_text = time.time()
                send({"id": "stub", "object": "chat.completion.chunk", "created": int(start), "model": model,
                      "choices": [{"index": 0, "delta": {"role": "assistant", "content": part}, "finish_reason": None}]})
                time.sleep(gap)
            send({"id": "stub", "object": "chat.completion.chunk", "created": int(start), "model": model,
                  "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                  "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})
            send("[DONE]")
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
            ended = "done"
        except (BrokenPipeError, ConnectionResetError):
            ended = "client_closed"                          # chat_stop / intervene / a killed turn
        note({"model": model, "stream": True, "mode": mode(), "t_start": start,
              "t_first_text": first_text, "t_end": time.time(), "ended": ended})

os.makedirs(DIR, exist_ok=True)
ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
'''


def _exec(name: str, *cmd: str, stdin: str | None = None, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", "exec", "-i", name, *cmd], input=stdin, capture_output=True,
                          text=True, timeout=timeout)


def _settings_off(web, key: str) -> bool:
    """Read the whole settings, flip one key, write them all back: api/settings_set.py builds a full
    Settings from the body, so a body with one key could reset the others."""
    status, body = web.api("/api/settings_get", {})
    current = body.get("settings", body) if isinstance(body, dict) else None
    if not isinstance(current, dict) or key not in current:
        return False
    current[key] = False
    status, out = web.api("/api/settings_set", {"settings": current})
    return status == 200 and isinstance(out, dict) and out.get(key, out.get("settings", {}).get(key)) is False


def stub_start(name: str, web) -> dict:
    """Start the stub, point the models at it, turn off memory and the update check. Returns what
    happened, for one door record."""
    _exec(name, "sh", "-c", f"mkdir -p {STUB_DIR} && cat > {STUB_DIR}/stub.py && echo fast > {STUB_DIR}/mode",
          stdin=STUB_SERVER)
    subprocess.run(["docker", "exec", "-d", name, PY, f"{STUB_DIR}/stub.py", str(STUB_PORT), STUB_DIR,
                    CHAT_MODEL, REPLY_TEXT], capture_output=True, timeout=30)
    up = False
    for _ in range(20):
        probe = _exec(name, PY, "-c", "import urllib.request,sys;"
                      f"print(urllib.request.urlopen('http://127.0.0.1:{STUB_PORT}/health',timeout=2).status)")
        if probe.stdout.strip() == "200":
            up = True
            break
        time.sleep(0.5)

    base = f"http://127.0.0.1:{STUB_PORT}/v1"

    def slot(model: str) -> dict:
        # The fields of the bundled Default preset. provider "other" = "Other OpenAI compatible"
        # (litellm openai, Chat Completions); a dummy key goes to .env as API_KEY_OTHER.
        return {"provider": "other", "name": model, "api_base": base, "api_key": "sk-a0pocket-door-stub",
                "ctx_length": 128000, "ctx_history": 0.7, "ctx_input": 0.7, "vision": False,
                "rl_requests": 0, "rl_input": 0, "rl_output": 0, "kwargs": {}}

    status, cfg = web.api("/api/plugins/_model_config/model_config_set",
                          {"config": {"chat_model": slot(CHAT_MODEL), "utility_model": slot(UTIL_MODEL)}})
    s_mem, mem = web.api("/api/plugins", {"action": "toggle_plugin", "plugin_name": "_memory", "enabled": False})
    update_off = _settings_off(web, "update_check_enabled")
    return {"stub_up": up, "model_config_set": status, "memory_off": s_mem == 200,
            "update_check_off": update_off, "cfg": str(cfg)[:120]}


def stub_set(name: str, mode: str) -> None:
    _exec(name, "sh", "-c", f"echo {mode if mode in ('fast', 'slow', 'sub', 'error', 'long') else 'fast'} > {STUB_DIR}/mode")


def stub_turns(name: str) -> list[dict]:
    out = _exec(name, "sh", "-c", f"cat {STUB_DIR}/turns.jsonl 2>/dev/null").stdout
    rows = []
    for line in out.splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    return rows


def stub_first_token_at(name: str) -> float | None:
    """Wall-clock time (container clock) of the first REPLY-TEXT character of the newest streamed
    chat turn. The JSON wrapper before the text is not counted."""
    for row in reversed(stub_turns(name)):
        if row.get("stream") and str(row.get("model", "")).endswith(CHAT_MODEL):
            return row.get("t_first_text")
    return None
