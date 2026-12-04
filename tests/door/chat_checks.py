"""chat_checks — the Stage 3 door checks (P2a chat routes and the live socket).

Called from door_gate.run_checks as `chat_checks(base, name, web, keys, door)`, where `door` is the
door_gate module object (it runs as __main__; importing it here would make a second copy with its
own empty RESULTS). Every refusal has a CONTROL that passes.

The socket client runs INSIDE the throwaway (Agent Zero's own python-socketio, as door_gate's
WS_PROBE does) and follows a list of steps. It prints `MARK <name>` lines while it runs, so the
door can act (remove a key, send a message) at the right moment, and one `RESULT <json>` at the end.

Reply checks need the stub model (tests/door/stub_model.py, through door.stub_start/stub_set).
"""

from __future__ import annotations

import hashlib
import json
import secrets
import subprocess
import time
import urllib.parse

# The client is socketio.AsyncClient (aiohttp, present in the image). MEASURED in a 2.16 throwaway:
# the sync Client has no websocket transport there (websocket-client is not installed), and a
# POLLING client's own disconnect() blocks for 30 s and more after an event (sync and async alike;
# the server still freed the socket's slot), while an async WEBSOCKET disconnect returns at once.
# So: websocket by default, polling only where a check asks for it, the RESULT line is printed
# BEFORE any final disconnect, every own disconnect has a 3 s limit, and the process ends with
# os._exit so nothing can hang it.
WS_CLIENT = r'''
import asyncio, json, os, sys, time
import socketio

steps = json.loads(sys.argv[1])
T0 = time.monotonic()
socks = {}

def now():
    return round(time.monotonic() - T0, 3)

def mark(name):
    print("MARK " + name + " " + str(now()), flush=True)

async def make(sid, transport, gzip):
    rec = {"acks": [], "events": [], "other": 0, "connected": False, "disconnected_at": None, "error": ""}
    c = socketio.AsyncClient(reconnection=False)
    c.on("a0pocket", lambda env: rec["events"].append(
        {"t": now(), "wall": time.time(), "data": (env or {}).get("data", env)}), namespace="/ws")
    c.on("*", lambda event, data=None: rec.__setitem__("other", rec["other"] + 1), namespace="/ws")
    # disconnect() runs this handler too: "bye" marks our OWN close, which must not count.
    c.on("disconnect", lambda *a: None if rec.get("bye") else rec.__setitem__("disconnected_at", now()),
         namespace="/ws")
    headers = {"Origin": "http://127.0.0.1:80", "Accept-Encoding": "gzip" if gzip else "identity"}
    try:
        await c.connect("http://127.0.0.1:80", namespaces=["/ws"], headers=headers, transports=[transport],
                        auth={"handlers": ["plugins/a0_pocket/v1/ws"]}, wait_timeout=10)
        rec["connected"] = True
    except Exception as e:
        rec["error"] = "connect:" + type(e).__name__
    socks[sid] = (c, rec)

def ours(ack):
    for r in (ack or {}).get("results", []) if isinstance(ack, dict) else []:
        if isinstance(r, dict) and r.get("ok") and isinstance(r.get("data"), dict):
            return r["data"]
    return None

async def bye(c, rec):
    rec["bye"] = True
    try:
        await asyncio.wait_for(c.disconnect(), 3)
    except Exception:
        pass

async def call(c, rec, event, data, timeout=10):
    t0 = now()
    try:
        ack = await c.call(event, data, namespace="/ws", timeout=timeout)
        rec["acks"].append({"event": event, "t0": t0, "t": now(), "data": ours(ack)})
    except Exception as e:
        rec["acks"].append({"event": event, "t0": t0, "t": now(), "data": None, "error": type(e).__name__})

async def main():
    for s in steps:
        op = s["op"]
        if op == "connect":
            await make(s["id"], s.get("transport", "websocket"), s.get("gzip", True))
        elif op == "hello_then_subscribe":
            c, rec = socks[s["id"]]
            def got_hello(*a, rec=rec):
                rec["acks"].append({"event": "hello", "t": now(), "data": ours(a[0] if a else None)})
            await c.emit("hello", s["hello"], namespace="/ws", callback=got_hello)   # NOT waited for
            await call(c, rec, "subscribe", s["subscribe"])
        elif op in ("hello", "subscribe", "unsubscribe", "emit"):
            c, rec = socks[s["id"]]
            await call(c, rec, s.get("event", op), s.get("data", {}), s.get("timeout", 10))
        elif op == "sleep":
            await asyncio.sleep(s["s"])
        elif op == "mark":
            mark(s["name"])
        elif op == "wait_events":
            c, rec = socks[s["id"]]
            end = time.monotonic() + s.get("timeout", 20)
            want = s["type"]
            while time.monotonic() < end:
                if any(e["data"].get("type") == want for e in rec["events"] if isinstance(e["data"], dict)):
                    break
                await asyncio.sleep(0.05)
        elif op == "disconnect":
            await bye(*socks[s["id"]])
        elif op == "cycles":
            for n in range(s["n"]):
                await make("cyc", "websocket", True)
                c, rec = socks["cyc"]
                await call(c, rec, "hello", s["hello"])
                await call(c, rec, "subscribe", s["subscribe"])
                await bye(c, rec)
            socks.pop("cyc", None)
    for c, rec in socks.values():
        rec["bye"] = True
    print("RESULT " + json.dumps({k: r for k, (c, r) in socks.items()}), flush=True)
    await asyncio.gather(*(bye(c, rec) for c, rec in socks.values()))

try:
    asyncio.run(main())
finally:
    sys.stdout.flush()
    os._exit(0)
'''


class Probe:
    """One socket client run inside the container, read line by line."""

    def __init__(self, name: str, py: str, steps: list[dict]):
        # The script goes as an argument, not on stdin: communicate() flushes a closed stdin and
        # raises "I/O operation on closed file" (measured in the first Stage 3 door run).
        self.p = subprocess.Popen(["docker", "exec", name, py, "-c", WS_CLIENT, json.dumps(steps)],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True)
        self.result: dict = {}
        self.marks: dict[str, float] = {}

    def wait_mark(self, mark: str, timeout: float = 60) -> bool:
        """readline blocks; the client's own steps all have timeouts, so it always ends."""
        end = time.time() + timeout
        while time.time() < end:
            line = self.p.stdout.readline()
            if not line:
                return False
            if line.startswith("MARK " + mark + " "):
                self.marks[mark] = float(line.split()[-1])
                return True
            if line.startswith("RESULT "):
                self.result = json.loads(line[7:])
                return False
        return False

    def finish(self, timeout: float = 120) -> dict:
        try:
            out, err = self.p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.p.kill()
            out, err = self.p.communicate()
        for line in out.splitlines():
            if line.startswith("RESULT "):
                self.result = json.loads(line[7:])
        if not self.result:
            self.result = {"_error": (out + err)[-300:]}
        return self.result


def run_probe(door, name: str, steps: list[dict], timeout: float = 120) -> dict:
    return Probe(name, door.PY, steps).finish(timeout)


def types(rec: dict) -> list[str]:
    return [e["data"].get("type") for e in rec.get("events", []) if isinstance(e.get("data"), dict)]


def ack(rec: dict, event: str) -> dict | None:
    for a in rec.get("acks", []):
        if a["event"] == event:
            return a.get("data")
    return None


def _json(raw) -> dict:
    try:
        out = json.loads(raw or b"{}")
    except ValueError:
        return {}
    return out if isinstance(out, dict) else {}


def chat_checks(base: str, name: str, web, keys: dict, door) -> None:
    record, phone, err_code = door.record, door.phone, door.err_code
    key1, key2 = keys.get("D", ""), keys.get("C", "")
    if not key1 or not key2:
        record("chat: two paired phones are left from the pairing checks", False, str(list(keys)))
        return
    hello1 = {"key": key1, "contract": "1.0"}
    hello2 = {"key": key2, "contract": "1.0"}

    # ---- get-only -------------------------------------------------------------------------
    ghost = "zz" + secrets.token_hex(4)
    refusals = []
    for method, route, body in (
            ("GET", f"/chat_history?context_id={ghost}", None),
            ("POST", "/chat_pause", {"context_id": ghost, "paused": True}),
            ("POST", "/chat_stop", {"context_id": ghost}),
            ("POST", "/chat_intervene", {"context_id": ghost, "text": "x"}),
            ("POST", "/chat_send", {"context_id": ghost, "text": "x"}),
            ("POST", "/chat_delete", {"context_id": ghost}),
            ("GET", f"/attachment_get?context_id={ghost}&name=a.txt", None)):
        s, b = phone(base, method, route, body=body, key=key1)
        refusals.append((route.split("?")[0], s, err_code(b)))
    s, b = door.Http(base).call("POST", door.PREFIX + f"/attachment_upload?context_id={ghost}&filename=a.txt",
                                b"x", {door.HEADER: "1.0", door.KEY_HEADER: key1,
                                       "Content-Type": "application/octet-stream"})
    refusals.append(("/attachment_upload", s, err_code(_json(b))))
    r = run_probe(door, name, [{"op": "connect", "id": "a"}, {"op": "hello", "id": "a", "data": hello1},
                               {"op": "subscribe", "id": "a", "data": {"context_id": ghost}}])
    sub = ack(r.get("a", {}), "subscribe") or {}
    s, b = phone(base, "GET", "/chats_list", key=key1)
    listed = [c["id"] for c in b.get("chats", [])] if isinstance(b, dict) else None
    record("chat get-only: an unknown chat ID is 404 chat_not_found on 8 routes and the socket's subscribe",
           all(st == 404 and code == "chat_not_found" for _, st, code in refusals)
           and sub.get("ok") is False and sub.get("error", {}).get("code") == "chat_not_found",
           f"{refusals} sub={sub}")
    record("chat get-only: after them, chats_list does NOT hold that ID (CONTROL: the list answered)",
           listed is not None and ghost not in listed, f"{len(listed or [])} chats")

    # ---- create, list, a web chat, a task chat ---------------------------------------------
    s, b = phone(base, "POST", "/chat_create", body={}, key=key1)
    cid = b.get("chat", {}).get("id", "") if isinstance(b, dict) else ""
    s2, h = phone(base, "GET", f"/chat_history?context_id={cid}", key=key1)
    # A0 itself logs a greeting into every new chat (extensions/python/agent_init/_10_initial_message.py),
    # as the web UI shows it: a new chat holds that one final assistant message and no user message.
    first = h.get("messages") if isinstance(h, dict) else None
    record("chat: CONTROL a created chat answers its history: only Agent Zero's own greeting",
           s == 200 and s2 == 200 and isinstance(first, list) and len(first) <= 1
           and all(m.get("role") == "assistant" and m.get("final") for m in first)
           and isinstance(h.get("log_version"), int), f"{s} {s2} {str(h)[:160]}")
    web_cid = "web" + secrets.token_hex(3)
    web.api("/api/chat_create", {"new_context": web_cid})
    task = web.api("/api/plugins/_scheduler/scheduler_task_create",
                   {"name": "door task", "prompt": "noop", "schedule": "0 0 1 1 *"})[1]
    task_cid = (task.get("task") or {}).get("context_id", "") if isinstance(task, dict) else ""
    s, b = phone(base, "GET", "/chats_list", key=key1)
    ids = [c["id"] for c in b.get("chats", [])] if isinstance(b, dict) else []
    s3, _ = phone(base, "GET", f"/chat_history?context_id={task_cid}", key=key1)
    record("chat list: a chat made in the web UI is listed; CONTROL a scheduled task's chat is not, and is 404",
           cid in ids and web_cid in ids and bool(task_cid) and task_cid not in ids and s3 == 404,
           f"phone={cid in ids} web={web_cid in ids} task={task_cid!r} in={task_cid in ids} {s3} {str(task)[:120]}")

    # ---- a chat whose ID is not one plain name: core chat_create takes ANY string ----------------
    # Its path would point at DATA_DIR/a0pocket-canary (attachments/zz/../../a0pocket-canary), so a
    # canary file there must survive a phone's chat_delete of it.
    odd_cid = "zz/../../a0pocket-canary"
    canary = f"{door.DATA_DIR}/a0pocket-canary"
    # attachments/zz must EXIST: the OS resolves zz/.. only through a real folder, so without it a broken
    # guard could never reach the canary and this record could not go red for the rmtree.
    door.in_container(name, "sh", "-c", f"mkdir -p {canary} {door.DATA_DIR}/attachments/zz && echo keep > {canary}/keep.txt")
    made = web.api("/api/chat_create", {"new_context": odd_cid})[1]
    q = urllib.parse.quote(odd_cid, safe="")
    s1, b1 = phone(base, "POST", "/chat_delete", body={"context_id": odd_cid}, key=key1)
    s2, _ = phone(base, "GET", f"/chat_history?context_id={q}", key=key1)
    s, b = phone(base, "GET", "/chats_list", key=key1)
    odd_ids = [c["id"] for c in b.get("chats", [])] if isinstance(b, dict) else []
    kept = door.in_container(name, "cat", f"{canary}/keep.txt").stdout.strip()
    door.in_container(name, "rmdir", f"{door.DATA_DIR}/attachments/zz")
    record("chat: a chat whose ID is not one plain name (core chat_create made it) is not listed, is 404 "
           "on chat_delete and chat_history, and a canary where its path points stays; CONTROL core made it",
           isinstance(made, dict) and made.get("ctxid") == odd_cid and odd_cid not in odd_ids
           and web_cid in odd_ids and s1 == 404 and err_code(b1) == "chat_not_found" and s2 == 404
           and kept == "keep", f"made={str(made)[:80]} listed={odd_cid in odd_ids} {s1} {s2} canary={kept!r}")

    # ---- bad input ----------------------------------------------------------------------
    s, b = phone(base, "GET", f"/chat_history?context_id={cid}&limit=abc", key=key1)
    s2, b2 = phone(base, "POST", "/chat_pause", body={"context_id": cid, "paused": "yes"}, key=key1)
    record("chat input: a bad limit and a non-boolean paused are 400 bad_request",
           s == 400 and err_code(b) == "bad_request" and s2 == 400 and err_code(b2) == "bad_request",
           f"{s} {s2}")
    s, b = phone(base, "POST", "/chat_pause", body={"context_id": cid, "paused": True}, key=key1)
    s2, b2 = phone(base, "POST", "/chat_pause", body={"context_id": cid, "paused": False}, key=key1)
    record("chat pause: CONTROL pause and unpause answer the new state",
           s == 200 and b.get("paused") is True and s2 == 200 and b2.get("paused") is False, f"{s} {s2}")

    # ---- no model yet: the send is refused with one sentence -------------------------------
    s, b = phone(base, "POST", "/chat_send", body={"context_id": cid, "text": "hello"}, key=key1)
    h = phone(base, "GET", f"/chat_history?context_id={cid}", key=key1)[1]
    record("chat send: with no chat model it is 409 model_not_configured and nothing is logged",
           s == 409 and err_code(b) == "model_not_configured" and isinstance(h, dict)
           and h.get("messages") == first, f"{s} {err_code(b)} before={len(first or [])} after={len(h.get('messages') or []) if isinstance(h, dict) else None}")
    n0 = len(phone(base, "GET", "/chats_list", key=key1)[1].get("chats", []))
    s, b = phone(base, "POST", "/chat_send", body={"text": "hello"}, key=key1)
    n1 = len(phone(base, "GET", "/chats_list", key=key1)[1].get("chats", []))
    record("chat send: with no chat model and NO context_id it is 409 and makes NO chat (CONTROL: the list answered)",
           s == 409 and err_code(b) == "model_not_configured" and n0 > 0 and n1 == n0,
           f"{s} {err_code(b)} chats {n0}->{n1}")

    attachment_checks(base, name, cid, key1, door)
    n_before = len(phone(base, "GET", "/chats_list", key=key1)[1].get("chats", []))
    s, b = phone(base, "POST", "/chat_send", body={"text": "x", "attachments": ["a.txt"]}, key=key1)
    n_after = len(phone(base, "GET", "/chats_list", key=key1)[1].get("chats", []))
    record("chat send: attachments with no context_id are 400 bad_request and make NO chat (CONTROL: the list answered)",
           s == 400 and err_code(b) == "bad_request" and n_before > 0 and n_after == n_before,
           f"{s} {err_code(b)} chats {n_before}->{n_after}")
    socket_auth_checks(base, name, web, cid, hello1, hello2, door)

    started = door.stub_start(name, web)
    record("chat reply: the stub model answers and Agent Zero points at it (memory and update check off)",
           all(started.get(k) for k in ("stub_up", "memory_off", "update_check_off"))
           and started.get("model_config_set") == 200, str(started))
    door.stub_set(name, "fast")
    reply_checks(base, name, web, cid, key1, key2, hello1, hello2, door)
    door.stub_set(name, "slow")
    slow_checks(base, name, web, key1, hello1, door)
    resume_delta_checks(base, name, key1, hello1, door)    # still the slow stub
    hygiene_checks(base, name, web, cid, hello1, door)
    delete_checks(base, name, web, key1, hello1, door)


def attachment_checks(base, name, cid, key, door) -> None:
    record, err_code = door.record, door.err_code
    up = door.PREFIX + "/attachment_upload"
    hdr = {door.HEADER: "1.0", door.KEY_HEADER: key, "Content-Type": "application/octet-stream"}
    data = secrets.token_bytes(1024)
    s, raw = door.Http(base).call("POST", f"{up}?context_id={cid}&filename=door.png", data, hdr)
    body = _json(raw)
    stored = body.get("name", "")
    s2, got = door.Http(base).call("GET", door.PREFIX + f"/attachment_get?context_id={cid}&name={stored}",
                                   None, {door.HEADER: "1.0", door.KEY_HEADER: key})
    record("attach: a 1 KB upload answers its name and SHA-256; CONTROL the same bytes come back",
           s == 200 and body.get("size") == 1024 and body.get("sha256") == hashlib.sha256(data).hexdigest()
           and s2 == 200 and got == data, f"{s} {s2} {str(body)[:80]}")
    s3, piece = door.Http(base).call("GET", door.PREFIX + f"/attachment_get?context_id={cid}&name={stored}", None,
                                     {door.HEADER: "1.0", door.KEY_HEADER: key, "Range": "bytes=100-199"})
    record("attach: a Range request is 206 with only those bytes (the app's video still reads parts; CONTROL above: 200 whole)",
           s3 == 206 and piece == data[100:200], f"{s3} {len(piece or b'')}")

    folder = f"{door.DATA_DIR}/attachments/{cid}"
    chunked = _big_post(name, door, f"{up}?context_id={cid}&filename=small.bin", key, 4096, chunked=True)
    after_chunked = door.in_container(name, "ls", "-A", folder).stdout.split()
    record("attach: a CHUNKED upload is 411 length_required and leaves no file (CONTROL: the 1 KB one stays)",
           chunked.startswith("411") and "length_required" in chunked and after_chunked == [stored],
           f"{chunked[:100]} files={after_chunked}")
    big = _big_post(name, door, f"{up}?context_id={cid}&filename=big.bin", key, 501 * 1024 * 1024, chunked=False)
    after_big = door.in_container(name, "ls", "-A", folder).stdout.split()
    record("attach: a 501 MB upload is 413 body_too_large and leaves no file",
           any(line.startswith("413") for line in big.splitlines()) and after_big == [stored],
           f"{big[:100]} files={after_big}")
    def _route_lines(status):                                  # Agent Zero's log: one line per failed call
        got = door.docker("logs", name, timeout=60)
        return (got.stdout + got.stderr).count(f"route=AttachmentUpload status={status} ")
    n400, n500 = _route_lines(400), _route_lines(500)
    short = _short_post(name, door, f"{up}?context_id={cid}&filename=short.bin", key)
    new400, new500 = _route_lines(400) - n400, _route_lines(500) - n500
    after_short = door.in_container(name, "ls", "-A", folder).stdout.split()
    record("attach: an upload that ends early (100 of 4096 bytes) leaves no file and is never a 500 "
           "(400 bad_request, or no answer to a phone that left)",
           after_short == [stored] and (short.startswith("400") and "bad_request" in short
                                        or short.startswith("no-answer")) and new500 == 0,
           f"{short[:120]} files={after_short} log: +{new400} x400 +{new500} x500")

    size30 = 30 * 1024 * 1024                                   # over the 25 MB of plugin 0.1.0
    ok30 = _big_post(name, door, f"{up}?context_id={cid}&filename=video30.mp4", key, size30, chunked=False)
    kept = [f for f in door.in_container(name, "ls", "-A", folder).stdout.split() if f.endswith("_video30.mp4")]
    on_disk = door.in_container(name, "stat", "-c", "%s", f"{folder}/{kept[0]}").stdout.strip() if kept else ""
    record("attach: a 30 MB upload (over 0.1.0's 25 MB) is stored whole",
           ok30.startswith("200") and on_disk == str(size30), f"{ok30[:100]} on_disk={on_disk}")
    for f in kept:
        door.in_container(name, "rm", "-f", f"{folder}/{f}")

    s, raw = door.Http(base).call("POST", f"{up}?context_id={cid}&filename=page.html", b"<script>x</script>", hdr)
    html = _json(raw).get("name", "")
    status, headers = _head(name, door, f"/attachment_get?context_id={cid}&name={html}", key)
    png_type = _head(name, door, f"/attachment_get?context_id={cid}&name={stored}", key)[1].get("content-type", "")
    record("attach: an HTML file comes back as application/octet-stream with nosniff; CONTROL a .png as image/png",
           status == 200 and "application/octet-stream" in headers.get("content-type", "")
           and headers.get("x-content-type-options") == "nosniff" and png_type.startswith("image/png"),
           f"{status} {headers.get('content-type')} png={png_type}")

    door.in_container(name, "ln", "-s", "/etc/passwd", f"{folder}/evil.txt")
    out = []
    for bad in ("../x", "..%2Fx", "/etc/passwd", ".hidden", "evil.txt", "a%00b"):
        q = bad if "%" in bad else urllib.parse.quote(bad, safe="")
        s, b = door.phone(base, "GET", f"/attachment_get?context_id={cid}&name={q}", key=key)
        out.append((bad, s, err_code(b)))
    s, b = door.phone(base, "GET", f"/attachment_get?context_id={cid}&name=nope.txt", key=key)
    record("attach: traversal, an absolute path, a dot name, a NUL and a planted symlink are 403 path_forbidden",
           all(st == 403 and c == "path_forbidden" for _, st, c in out), str(out))
    record("attach: CONTROL a missing name inside the folder is 404 not_found (not 403)",
           s == 404 and err_code(b) == "not_found", f"{s}")
    door.in_container(name, "rm", "-f", f"{folder}/evil.txt")


def _big_post(name, door, path, key, size, chunked) -> str:
    """One upload from inside the container (http.client). chunked=False sends a Content-Length."""
    script = ("import http.client, sys\n"
              "size, chunked = int(sys.argv[2]), sys.argv[4] == '1'\n"
              "c = http.client.HTTPConnection('127.0.0.1', 80, timeout=120)\n"
              "def body():\n"
              "    left = size\n"
              "    while left > 0:\n"
              "        n = min(65536, left); left -= n\n"
              "        yield b'x' * n\n"
              f"h = {{'{door.HEADER}': '1.0', '{door.KEY_HEADER}': sys.argv[3],\n"
              "     'Content-Type': 'application/octet-stream'}\n"
              "if chunked:\n"
              "    h['Transfer-Encoding'] = 'chunked'\n"
              "else:\n"
              "    h['Content-Length'] = str(size)\n"
              "try:\n"
              "    c.request('POST', sys.argv[1], body=body(), encode_chunked=chunked, headers=h)\n"
              "except OSError as err:\n"
              "    print('send-stopped', type(err).__name__)\n"   # the server may answer early and close
              "try:\n"
              "    r = c.getresponse(); print(r.status, r.read()[:200].decode('utf-8', 'replace'))\n"
              "except Exception as err:\n"
              "    print('no-answer', type(err).__name__)\n")
    out = door.in_container(name, door.PY, "-c", script, path, str(size), key, "1" if chunked else "0").stdout
    lines = [ln for ln in out.splitlines() if not ln.startswith("send-stopped")]
    return "\n".join(lines).strip() or out.strip()


def _short_post(name, door, path, key) -> str:
    """An upload whose body ends early: Content-Length 4096, 100 bytes sent, then the phone stops
    sending (shutdown of the write side) and reads whatever Agent Zero answers."""
    script = ("import socket, sys\n"
              "s = socket.create_connection(('127.0.0.1', 80), timeout=30)\n"
              f"head = ('POST ' + sys.argv[1] + ' HTTP/1.1\\r\\nHost: 127.0.0.1\\r\\n{door.HEADER}: 1.0\\r\\n'\n"
              f"        '{door.KEY_HEADER}: ' + sys.argv[2] + '\\r\\nContent-Type: application/octet-stream\\r\\n'\n"
              "        'Content-Length: 4096\\r\\nConnection: close\\r\\n\\r\\n')\n"
              "s.sendall(head.encode() + b'x' * 100)\n"
              "s.shutdown(socket.SHUT_WR)\n"
              "data = b''\n"
              "try:\n"
              "    while True:\n"
              "        chunk = s.recv(65536)\n"
              "        if not chunk: break\n"
              "        data += chunk\n"
              "except OSError as err:\n"
              "    print('recv-stopped', type(err).__name__)\n"
              "line = data.split(b'\\r\\n', 1)[0].decode('latin-1')\n"
              "print(line.split(' ')[1] if line.startswith('HTTP/') else 'no-answer', data[-200:].decode('utf-8', 'replace'))\n")
    out = door.in_container(name, door.PY, "-c", script, path, key).stdout
    return "\n".join(ln for ln in out.splitlines() if not ln.startswith("recv-stopped")).strip() or out.strip()


def _head(name, door, route, key) -> tuple[int, dict]:
    script = ("import urllib.request, sys, json\n"
              "r = urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:80' + sys.argv[1], "
              f"headers={{'{door.HEADER}': '1.0', '{door.KEY_HEADER}': sys.argv[2]}}))\n"
              "print(json.dumps([r.status, {k.lower(): v for k, v in r.headers.items()}]))\n")
    out = door.in_container(name, door.PY, "-c", script, door.PREFIX + route, key).stdout.strip()
    try:
        status, headers = json.loads(out.splitlines()[-1])
        return status, headers
    except (ValueError, IndexError):
        return 0, {}


def socket_auth_checks(base, name, web, cid, hello1, hello2, door) -> None:
    record = door.record
    r = run_probe(door, name, [
        {"op": "connect", "id": "silent"},
        {"op": "connect", "id": "bad"}, {"op": "hello", "id": "bad",
                                         "data": {"key": hello1["key"].split(".")[0] + ".wrong", "contract": "1.0"}},
        {"op": "connect", "id": "major"}, {"op": "hello", "id": "major", "data": {**hello1, "contract": "2.0"}},
        {"op": "connect", "id": "early"}, {"op": "subscribe", "id": "early", "data": {"context_id": cid}},
        {"op": "connect", "id": "good"}, {"op": "hello", "id": "good", "data": hello1},
        {"op": "emit", "id": "good", "event": "zzz_unknown", "data": {}},
        {"op": "subscribe", "id": "good", "data": {"context_id": cid}},
        {"op": "sleep", "s": 12}], timeout=90)
    silent, bad, major, early, good = (r.get(k, {}) for k in ("silent", "bad", "major", "early", "good"))
    record("ws: no hello in 10 s -> disconnected by the server (9-13 s) with ZERO a0pocket events",
           silent.get("connected") and 9 <= (silent.get("disconnected_at") or 0) <= 13 and types(silent) == [],
           f"{silent.get('disconnected_at')} {types(silent)} {silent.get('error')} {str(r.get('_error', ''))[:120]}")

    def quick(x) -> bool:
        # t0 = when the hello was SENT (a refused hello gets no answer, so "t" is the 10 s timeout).
        sent = next((a["t0"] for a in x.get("acks", []) if a["event"] == "hello"), None)
        gone = x.get("disconnected_at")
        return sent is not None and gone is not None and gone - sent <= 2.0

    record("ws: a wrong key and a wrong contract MAJOR -> disconnected within 2 s, ZERO events",
           all(quick(x) and types(x) == [] and ack(x, "hello") is None for x in (bad, major)),
           f"bad={bad.get('acks')} {bad.get('disconnected_at')} major={major.get('disconnected_at')}")
    # Within 2 s of SENDING the event: the 10 s hello deadline would close it later anyway.
    sent_early = next((a["t0"] for a in early.get("acks", []) if a["event"] == "subscribe"), None)
    gone_early = early.get("disconnected_at")
    record("ws: an event before hello -> disconnected within 2 s of it, ZERO events",
           sent_early is not None and gone_early is not None and gone_early - sent_early <= 2.0
           and types(early) == [], f"sent={sent_early} gone={gone_early}")
    g = ack(good, "hello") or {}
    record("ws: CONTROL a good key -> hello ok with its device ID, still connected after 12 s",
           g.get("ok") is True and g.get("device_id") == hello1["key"].split(".")[0]
           and good.get("disconnected_at") is None, f"{g} {good.get('disconnected_at')}")
    record("ws: an unknown event gets no answer and the socket stays; CONTROL subscribe after it works",
           ack(good, "zzz_unknown") is None and (ack(good, "subscribe") or {}).get("ok") is True
           and good.get("disconnected_at") is None, str(good.get("acks"))[:160])

    r = run_probe(door, name, [{"op": "connect", "id": "fast"},
                               {"op": "hello_then_subscribe", "id": "fast", "hello": hello1,
                                "subscribe": {"context_id": cid}},
                               {"op": "sleep", "s": 2}])
    fast = r.get("fast", {})
    record("ws: hello and subscribe sent WITHOUT waiting for the hello's answer both succeed; the socket stays",
           (ack(fast, "hello") or {}).get("ok") is True and (ack(fast, "subscribe") or {}).get("ok") is True
           and fast.get("disconnected_at") is None, f"{fast.get('acks')} gone={fast.get('disconnected_at')}")

    steps = []
    for n in range(4):
        steps += [{"op": "connect", "id": f"s{n}"}, {"op": "hello", "id": f"s{n}", "data": hello1}]
    steps += [{"op": "connect", "id": "other"}, {"op": "hello", "id": "other", "data": hello2},
              {"op": "mark", "name": "open"}, {"op": "sleep", "s": 4}]
    p = Probe(name, door.PY, steps)
    opened = p.wait_mark("open", 60)
    status = web.api(door.PAGE, {"action": "status"})[1] if opened else {}
    r = p.finish()
    gone = [k for k in ("s0", "s1", "s2", "s3") if r.get(k, {}).get("disconnected_at") is not None]
    record("ws: a 4th socket of one phone is disconnected with ZERO events; 3 stay; CONTROL another phone's socket is accepted",
           gone == ["s3"] and types(r.get("s3", {})) == []
           and (ack(r.get("other", {}), "hello") or {}).get("ok") is True, f"gone={gone}")
    record("ws: the pairing page counts the 4 open sockets (3 + 1) while they are open",
           isinstance(status, dict) and status.get("sockets") == 4, str(status)[:120])

    code = door.make_code(web)
    s, b = door.pair(base, code, "door phone E")
    key_e = door.full_key(b)
    p = Probe(name, door.PY, [
        {"op": "connect", "id": "e"}, {"op": "hello", "id": "e", "data": {"key": key_e, "contract": "1.0"}},
        {"op": "subscribe", "id": "e", "data": {"context_id": cid}},
        {"op": "connect", "id": "idle"}, {"op": "hello", "id": "idle", "data": {"key": key_e, "contract": "1.0"}},
        {"op": "connect", "id": "keep"}, {"op": "hello", "id": "keep", "data": hello1},
        {"op": "mark", "name": "ready"}, {"op": "sleep", "s": 8}])
    ready = p.wait_mark("ready", 60)
    if ready:
        web.api(door.PAGE, {"action": "remove", "device_id": key_e.split(".")[0]})
    r = p.finish()
    e, keep, idle = r.get("e", {}), r.get("keep", {}), r.get("idle", {})
    idle_gone = idle.get("disconnected_at")
    record("ws: a removed phone's socket with NO subscription is closed within 6 s too",
           ready and (ack(idle, "hello") or {}).get("ok") is True and idle_gone is not None
           and p.marks.get("ready") is not None and idle_gone - p.marks["ready"] <= 6.5,
           f"hello={ack(idle, 'hello')} gone={idle_gone} removed={p.marks.get('ready')}")
    removed_t = p.marks.get("ready")
    gone_t = e.get("disconnected_at")
    late = [x for x in e.get("events", []) if removed_t is not None and x["t"] > removed_t + 0.5]
    record("ws: a key removed on the page ends its open socket within 6 s, with no event after the removal",
           ready and gone_t is not None and removed_t is not None and gone_t - removed_t <= 6.5 and late == [],
           f"ready={ready} removed={removed_t} gone={gone_t} late={[x['data'].get('type') for x in late]}")
    record("ws: CONTROL another phone's socket stays connected", keep.get("disconnected_at") is None,
           str(keep.get("disconnected_at")))


def reply_checks(base, name, web, cid, key1, key2, hello1, hello2, door) -> None:
    record = door.record
    hist = door.phone(base, "GET", f"/chat_history?context_id={cid}", key=key1)[1]
    s, other = door.phone(base, "POST", "/chat_create", body={}, key=key2)
    other_cid = other.get("chat", {}).get("id", "") if isinstance(other, dict) else ""
    for transport, gzip in (("polling", True), ("polling", False), ("websocket", False)):
        p = Probe(name, door.PY, [
            {"op": "connect", "id": "p1", "transport": transport, "gzip": gzip},
            {"op": "hello", "id": "p1", "data": hello1},
            {"op": "subscribe", "id": "p1", "data": {"context_id": cid, "log_guid": hist.get("log_guid"),
                                                     "from_version": hist.get("log_version")}},
            {"op": "connect", "id": "p2"}, {"op": "hello", "id": "p2", "data": hello2},
            {"op": "subscribe", "id": "p2", "data": {"context_id": other_cid}},
            {"op": "mark", "name": "ready"},
            {"op": "wait_events", "id": "p1", "type": "message", "timeout": 5},
            {"op": "sleep", "s": 10}])
        ready = p.wait_mark("ready", 60)
        s, b = door.phone(base, "POST", "/chat_send", body={"context_id": cid, "text": "door hello"}, key=key1) \
            if ready else (0, {})
        r = p.finish()
        t1, t2 = types(r.get("p1", {})), types(r.get("p2", {}))
        order_ok = _reply_shape(r.get("p1", {}))
        first_token = door.stub_first_token_at(name)
        first_event = _first_delta_t(r.get("p1", {}))
        label = f"{transport} gzip={'on' if gzip else 'off'}"
        record(f"ws reply ({label}): user message, running, delta(s), the final reply, idle, in order",
               s == 200 and order_ok, f"{s} {str(b)[:100] if s != 200 else ''} {t1}")
        record(f"ws reply ({label}): the first delta < 2 s after the stub's first token",
               first_token is not None and first_event is not None and first_event - first_token < 2.0,
               f"token={first_token} delta={first_event}")
        record(f"ws reply ({label}): a phone subscribed to ANOTHER chat gets none of it (CONTROL: it got its own state)",
               "delta" not in t2 and "message" not in t2 and "state" in t2, str(t2))
        hist = door.phone(base, "GET", f"/chat_history?context_id={cid}", key=key1)[1]

    before = door.phone(base, "GET", f"/chat_history?context_id={cid}", key=key1)[1]
    p = Probe(name, door.PY, [{"op": "connect", "id": "p"}, {"op": "hello", "id": "p", "data": hello1},
                              {"op": "subscribe", "id": "p", "data": {"context_id": cid}},   # live only
                              {"op": "mark", "name": "ready"}, {"op": "sleep", "s": 8}])
    if p.wait_mark("ready", 60):
        web.api("/api/message_async", {"text": "from the web", "context": cid})
    rec = p.finish().get("p", {})
    record("ws reply: a turn started in the WEB UI streams LIVE to a subscribed phone (same shape as a phone turn)",
           _reply_shape(rec), str(types(rec)))

    # The old app's "stuck pill": a reply that ENDED while the phone was away must come back when the
    # phone subscribes from its old cursor. CONTROL: a live-only subscribe gets none of it.
    r = run_probe(door, name, [
        {"op": "connect", "id": "back"}, {"op": "hello", "id": "back", "data": hello1},
        {"op": "subscribe", "id": "back", "data": {"context_id": cid, "log_guid": before.get("log_guid"),
                                                   "from_version": before.get("log_version")}},
        {"op": "connect", "id": "now"}, {"op": "hello", "id": "now", "data": hello2},
        {"op": "subscribe", "id": "now", "data": {"context_id": cid}},
        {"op": "sleep", "s": 3}])
    finals = [e["data"] for e in r.get("back", {}).get("events", [])
              if e["data"].get("type") == "message" and e["data"].get("role") == "assistant"
              and e["data"].get("final")]
    now_msgs = [t for t in types(r.get("now", {})) if t in ("message", "delta")]
    record("ws resume: a reply that ended while away comes back FINAL from the old cursor; CONTROL live-only gets no message",
           len(finals) >= 1 and now_msgs == [], f"finals={len(finals)} live_only={now_msgs}")


def slow_checks(base, name, web, key, hello, door) -> None:
    record = door.record
    cid = door.phone(base, "POST", "/chat_create", body={}, key=key)[1].get("chat", {}).get("id", "")
    p = Probe(name, door.PY, [{"op": "connect", "id": "p"}, {"op": "hello", "id": "p", "data": hello},
                              {"op": "subscribe", "id": "p", "data": {"context_id": cid}},
                              {"op": "mark", "name": "ready"}, {"op": "sleep", "s": 14}])
    p.wait_mark("ready", 60)
    door.phone(base, "POST", "/chat_send", body={"context_id": cid, "text": "slow one"}, key=key)
    time.sleep(1.5)
    s, iv = door.phone(base, "POST", "/chat_intervene", body={"context_id": cid, "text": "and this"}, key=key)
    time.sleep(1.0)
    s2, pz = door.phone(base, "POST", "/chat_pause", body={"context_id": cid, "paused": True}, key=key)
    time.sleep(1.0)
    s3, st = door.phone(base, "POST", "/chat_stop", body={"context_id": cid}, key=key)
    r = p.finish().get("p", {})
    states = [e["data"] for e in r.get("events", []) if e["data"].get("type") == "state"]
    record("slow: intervene on a running chat answers intervened=true", s == 200 and iv.get("intervened") is True,
           f"{s} {iv}")
    record("slow: pause shows on the socket as state paused=true",
           s2 == 200 and any(x.get("paused") is True for x in states), str(states)[-200:])
    record("slow: stop mid-reply answers stopped=true and the socket shows running=false after it",
           s3 == 200 and st.get("stopped") is True and bool(states) and states[-1].get("running") is False,
           f"{s3} {st} last={states[-1] if states else None}")
    s4, after = door.phone(base, "POST", "/chat_stop", body={"context_id": cid}, key=key)
    record("slow: CONTROL a second stop answers stopped=false (nothing runs)",
           s4 == 200 and after.get("stopped") is False, f"{s4} {after}")


def _app_text(text: str, d: dict) -> str:
    """The app's rule for a delta: replace -> the whole text so far; else add."""
    return d.get("text", "") if d.get("replace") else (text or "") + d.get("text", "")


def resume_delta_checks(base, name, key, hello, door) -> None:
    """CONTRACT: on a subscription the FIRST delta of each message is replace:true, also on a replay from
    from_version. So a phone that already holds part of a growing reply and subscribes again (a reconnect)
    does not double it. Needs the slow stub (about 6 s of deltas)."""
    record = door.record
    cid = door.phone(base, "POST", "/chat_create", body={}, key=key)[1].get("chat", {}).get("id", "")
    hist = door.phone(base, "GET", f"/chat_history?context_id={cid}", key=key)[1]
    p = Probe(name, door.PY, [
        {"op": "connect", "id": "live"}, {"op": "hello", "id": "live", "data": hello},
        {"op": "subscribe", "id": "live", "data": {"context_id": cid}},
        {"op": "mark", "name": "ready"},
        {"op": "wait_events", "id": "live", "type": "delta", "timeout": 20},
        {"op": "sleep", "s": 1.0},                                   # the live phone now holds part of the reply
        {"op": "connect", "id": "late"}, {"op": "hello", "id": "late", "data": hello},
        {"op": "subscribe", "id": "late", "data": {"context_id": cid, "log_guid": hist.get("log_guid"),
                                                   "from_version": hist.get("log_version")}},
        {"op": "sleep", "s": 9}])
    ready = p.wait_mark("ready", 60)
    s, _ = door.phone(base, "POST", "/chat_send", body={"context_id": cid, "text": "door resume"}, key=key) \
        if ready else (0, {})
    r = p.finish()
    live, late = r.get("live", {}), r.get("late", {})
    final = next((e["data"] for e in live.get("events", []) if e["data"].get("type") == "message"
                  and e["data"].get("role") == "assistant" and e["data"].get("final")), {})
    no, full = final.get("no"), final.get("content", "")
    cut = next((a["t0"] for a in late.get("acks", []) if a["event"] == "subscribe"), -1.0)

    def deltas(rec, before=None):
        return [e["data"] for e in rec.get("events", []) if e["data"].get("type") == "delta"
                and e["data"].get("no") == no and (before is None or e["t"] < before)]

    live_all = held = ""
    for d in deltas(live):
        live_all = _app_text(live_all, d)
    for d in deltas(live, cut):                                      # what the phone held when it subscribed again
        held = _app_text(held, d)
    late_d = deltas(late)
    app = held
    for d in late_d:
        app = _app_text(app, d)
    control = s == 200 and len(deltas(live)) >= 2 and bool(live_all) and full.startswith(live_all)
    record("ws resume CONTROL: a live phone gets >= 2 deltas of a slow reply, and they build a start of the final text",
           control, f"send={s} live_deltas={len(deltas(live))} built={len(live_all)} final={len(full)}")
    record("ws resume: a phone that subscribes again MID-reply gets that reply's first delta as replace:true, and "
           "the text it held plus the new deltas is a start of the final text (no doubled text)",
           control and bool(held) and bool(late_d) and late_d[0].get("replace") is True
           and full.startswith(app) and len(app) >= len(held),
           f"held={len(held)} late_deltas={len(late_d)} first_replace={late_d[0].get('replace') if late_d else None} "
           f"app={len(app)} final={len(full)} doubled={not full.startswith(app)}")


def hygiene_checks(base, name, web, cid, hello, door) -> None:
    record = door.record
    find_pid = ("import os\n"
                "for p in sorted(os.listdir('/proc'), key=lambda x: int(x) if x.isdigit() else 0):\n"
                "    try:\n"
                "        if p.isdigit() and b'run_ui.py' in open(f'/proc/{p}/cmdline', 'rb').read():\n"
                "            print(p); break\n"
                "    except OSError:\n"
                "        pass\n")
    pid = door.in_container(name, door.PY, "-c", find_pid).stdout.strip()

    def count(sub: str) -> int:
        out = door.in_container(name, "sh", "-c", f"ls /proc/{pid}/{sub} | wc -l").stdout.strip()
        return int(out) if pid and out.isdigit() else -1

    # The idle noise first: the same counts 10 s apart with nothing of ours running.
    fd_a, th_a = count("fd"), count("task")
    time.sleep(10)
    fd0, th0 = count("fd"), count("task")
    run_probe(door, name, [{"op": "cycles", "n": 50, "hello": hello, "subscribe": {"context_id": cid}}], timeout=300)
    time.sleep(3)
    fd1, th1 = count("fd"), count("task")
    status = web.api(door.PAGE, {"action": "status"})[1]
    record("hygiene: after 50 connect/hello/subscribe/disconnect cycles the page counts 0 open sockets",
           isinstance(status, dict) and status.get("sockets") == 0, str(status)[:120])
    noise_fd, noise_th = abs(fd0 - fd_a), abs(th0 - th_a)
    record("hygiene: open files and threads of Agent Zero are back near the start (+5 files, +2 threads, plus the idle noise)",
           pid != "" and fd0 > 0 and fd1 - fd0 <= 5 + noise_fd and th1 - th0 <= 2 + noise_th,
           f"pid={pid} idle fd {fd_a}->{fd0} threads {th_a}->{th0}; after fd {fd1} threads {th1}")


def delete_checks(base, name, web, key, hello, door) -> None:
    record = door.record
    keep = door.phone(base, "POST", "/chat_create", body={}, key=key)[1].get("chat", {}).get("id", "")
    cid = door.phone(base, "POST", "/chat_create", body={}, key=key)[1].get("chat", {}).get("id", "")
    door.Http(base).call("POST", door.PREFIX + f"/attachment_upload?context_id={cid}&filename=a.txt", b"a",
                         {door.HEADER: "1.0", door.KEY_HEADER: key, "Content-Type": "application/octet-stream"})
    had_folder = door.path_exists(name, f"{door.DATA_DIR}/attachments/{cid}")
    p = Probe(name, door.PY, [{"op": "connect", "id": "p"}, {"op": "hello", "id": "p", "data": hello},
                              {"op": "subscribe", "id": "p", "data": {"context_id": cid}},
                              {"op": "mark", "name": "ready"}, {"op": "sleep", "s": 3}])
    p.wait_mark("ready", 60)
    s, b = door.phone(base, "POST", "/chat_delete", body={"context_id": cid}, key=key)
    t = types(p.finish().get("p", {}))
    ids = [c["id"] for c in door.phone(base, "GET", "/chats_list", key=key)[1].get("chats", [])]
    folder_gone = not door.path_exists(name, f"{door.DATA_DIR}/attachments/{cid}")
    record("delete: the chat, its attachments and its listing are gone; its socket got chat_gone",
           s == 200 and cid not in ids and had_folder and folder_gone and "chat_gone" in t,
           f"{s} listed={cid in ids} had={had_folder} folder_gone={folder_gone} {t}")
    record("delete: CONTROL another chat is still listed", keep in ids, str(len(ids)))


def _reply_shape(rec: dict) -> bool:
    """One turn, seen live: the user message, running, 1+ deltas, the FINAL assistant message, idle.
    Activity events may sit anywhere; consecutive deltas count as one."""
    seen = []
    for e in rec.get("events", []):
        d = e.get("data") if isinstance(e.get("data"), dict) else {}
        t = d.get("type")
        if t == "message":
            t = "user" if d.get("role") == "user" else ("final" if d.get("final") else "partial")
        elif t == "state":
            t = "running" if d.get("running") else "idle"
        elif t != "delta":
            continue
        if not (seen and seen[-1] == t == "delta"):
            seen.append(t)
    while seen and seen[0] == "idle":                 # the first tick always reports the state it finds
        seen.pop(0)
    return seen == ["user", "running", "delta", "final", "idle"]


def _first_delta_t(rec: dict) -> float | None:
    """Wall-clock time (inside the container) of the first delta; the stub's first-token time is
    taken on the same clock."""
    for e in rec.get("events", []):
        if isinstance(e.get("data"), dict) and e["data"].get("type") == "delta":
            return e.get("wall")
    return None
