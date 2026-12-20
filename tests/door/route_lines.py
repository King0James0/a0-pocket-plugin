"""route_lines — plan P6: ONE PASS or FAIL line per route of CONTRACT.md (and one for the socket).

Each line checks its route ALONE. The data a line needs (a phone key, a chat, a file, a task, list
rows) is made through Agent Zero's own routes, `docker exec` or SQL, NEVER through another CONTRACT
route (pair's code comes from the plugin's admin page, which no CONTRACT route serves). So one phone
handler broken on purpose turns exactly its own line red (the plan's red drill).
The deep checks stay in pairing_checks, chat_checks and stage4_checks; these lines say "this route
answers as the contract says" for every route, on every Agent Zero image the release gate runs.

Called last from door_gate.run_checks as route_lines(base, name, web, door). Needs the stub model ON
(chat_checks leaves it on).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time

from chat_checks import ack, run_probe

CONTRACT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "CONTRACT.md")
HEADING = re.compile(r"^### `([A-Z, ]+) ([a-z0-9_/]+)`", re.M)    # the same pattern as tests/smoke_contract.py


def contract_routes() -> set[tuple[str, str]]:
    """Every `### METHOD name` heading of CONTRACT.md; `GET, POST name` names one route twice."""
    text = open(CONTRACT, encoding="utf-8").read()
    return {(m.strip(), name) for methods, name in HEADING.findall(text) for m in methods.split(",")}


class Fix:
    """The test data, made without the plugin's own routes."""

    def __init__(self, base, name, web, door):
        self.base, self.name, self.web, self.door = base, name, web, door

    def key(self) -> str:
        dev, raw = "ph-" + secrets.token_hex(8), secrets.token_urlsafe(32)
        now = time.time()
        self.door.sql(self.name, "INSERT INTO devices(id, name, key_sha256, created_at, last_seen, app_version, contract) "
                                 "VALUES(?, ?, ?, ?, ?, ?, ?)",
                      dev, "route lines", hashlib.sha256(raw.encode()).hexdigest(), now, now, "gate", "1.0")
        return f"{dev}.{raw}"

    def chat(self) -> str:
        cid = "rl" + secrets.token_hex(4)
        self.web.api("/api/chat_create", {"new_context": cid})
        return cid

    def file_in_chat(self, cid: str, data: bytes) -> str:
        stored = secrets.token_hex(6) + "_rl.txt"
        folder = f"{self.door.DATA_DIR}/attachments/{cid}"
        self.door.in_container(self.name, "sh", "-c", f"mkdir -p {folder} && cat > {folder}/{stored}",
                               stdin=data.decode())
        return stored

    def task(self) -> str:
        status, body = self.web.api("/api/plugins/_scheduler/scheduler_task_create",
                                    {"name": "rl " + secrets.token_hex(3), "prompt": "noop", "schedule": "0 0 1 1 *"})
        return ((body.get("task") or {}).get("uuid", "") if isinstance(body, dict) else "")

    def core_task_ids(self) -> set:
        status, body = self.web.api("/api/plugins/_scheduler/scheduler_tasks_list", {})
        return {t.get("uuid") for t in (body.get("tasks", []) if isinstance(body, dict) else [])}

    def rows(self, key: str, n: int) -> list[int]:
        dev = key.split(".")[0]
        for i in range(n):
            self.door.sql(self.name, "INSERT INTO inbox(device_id, kind, context_id, title, preview, source_key, created_at) "
                                     "VALUES(?, 'alert', 'rl', 'rl', 'rl', ?, ?)", dev, f"rl:{secrets.token_hex(4)}", time.time())
        return [r[0] for r in json.loads(self.door.sql(self.name, "SELECT id FROM inbox WHERE device_id=?", dev) or "[]")]


def route_lines(base: str, name: str, web, door) -> None:
    f = Fix(base, name, web, door)
    key = f.key()

    def call(method, route, body=None, k=key):
        return door.phone(base, method, "/" + route, body=body, key=k)

    def raw(method, route, data=None, headers=None, k=key):
        h = {door.HEADER: "1.0", door.KEY_HEADER: k, **(headers or {})}
        return door.Http(base).call(method, door.PREFIX + "/" + route, data, h)

    def ok(s, b, **want) -> tuple[bool, str]:
        good = s == 200 and isinstance(b, dict) and b.get("ok") is True \
            and all(b.get(k) == v for k, v in want.items())
        return good, f"{s} {str(b)[:120]}"

    # ---- one function per route: (method, route) -> (ok, detail) --------------------------------

    def health():
        s, b = door.phone(base, "GET", "/health")
        good = s == 200 and isinstance(b, dict) and b.get("ok") is True and b.get("contract") == door.CONTRACT \
            and b.get("name") == "a0 pocket plugin" and bool(b.get("version"))      # CONTRACT "GET health"
        return good, f"{s} {str(b)[:120]}"

    def pair():
        s, b = door.pair(base, door.make_code(web), "route lines")       # the code comes from the web page
        return s == 200 and bool(door.full_key(b)), f"{s} {str(b)[:80]}"

    def session():
        s, b = call("GET", "session")
        return s == 200 and isinstance(b, dict) and b.get("device_id") == key.split(".")[0], f"{s} {str(b)[:120]}"

    def unpair():
        k2 = f.key()
        s, b = call("POST", "unpair", {}, k=k2)
        gone = json.loads(door.sql(name, "SELECT COUNT(*) FROM devices WHERE id=?", k2.split(".")[0]) or "[[1]]")[0][0] == 0
        return s == 200 and gone, f"{s} gone={gone}"

    def chats_list():
        cid = f.chat()
        s, b = call("GET", "chats_list")
        ids = [c.get("id") for c in b.get("chats", [])] if isinstance(b, dict) else []
        return s == 200 and cid in ids, f"{s} listed={cid in ids}"

    def chat_create():
        s, b = call("POST", "chat_create", {})
        return s == 200 and bool((b.get("chat") or {}).get("id")) if isinstance(b, dict) else False, f"{s} {str(b)[:100]}"

    def chat_delete():
        cid = f.chat()
        f.file_in_chat(cid, b"x")
        s, b = call("POST", "chat_delete", {"context_id": cid})
        folder_gone = not door.path_exists(name, f"{door.DATA_DIR}/attachments/{cid}")
        good, d = ok(s, b, context_id=cid)
        return good and folder_gone, f"{d} folder_gone={folder_gone}"

    def chat_history():
        cid = f.chat()
        s, b = call("GET", f"chat_history?context_id={cid}")
        good, d = ok(s, b, context_id=cid)            # a new chat holds Agent Zero's own greeting, so not []
        msgs = b.get("messages") if isinstance(b, dict) else None
        return good and isinstance(msgs, list) and all("no" in m and "role" in m for m in msgs), d

    def chat_send():
        cid = f.chat()
        s, b = call("POST", "chat_send", {"context_id": cid, "text": "route lines"})
        return ok(s, b, context_id=cid, created=False)

    def chat_intervene():
        cid = f.chat()
        s, b = call("POST", "chat_intervene", {"context_id": cid, "text": "route lines"})
        return ok(s, b, context_id=cid)

    def chat_pause():
        cid = f.chat()
        s, b = call("POST", "chat_pause", {"context_id": cid, "paused": True})
        return ok(s, b, paused=True)

    # ---- 0.2.0 menu routes (the deep checks are in menu_checks) -----------------------------------

    def chat_info():
        cid = f.chat()
        s, b = call("GET", f"chat_info?context_id={cid}")
        good = s == 200 and isinstance(b, dict) and b.get("context_id") == cid \
            and isinstance(b.get("context_window"), int) and b["context_window"] > 0
        return good, f"{s} {str(b)[:120]}"

    def chat_update():
        cid = f.chat()
        s, b = call("POST", "chat_update", {"context_id": cid, "archived": True})
        stored = door.sql(name, "SELECT COUNT(*) FROM archived WHERE context_id=?", cid)
        return s == 200 and isinstance(b, dict) and b.get("archived") is True and stored == "[[1]]", f"{s} {stored}"

    def chat_compact():
        cid = f.chat()                     # a new chat: Agent Zero's own compaction refuses with its sentence
        s, b = call("POST", "chat_compact", {"context_id": cid, "action": "stats"})
        err = b.get("error", {}) if isinstance(b, dict) else {}
        return s == 400 and err.get("code") == "agent_zero_refused" and "compact" in err.get("message", ""), \
            f"{s} {err}"

    # ---- 1.2 project routes (the deep checks are in project_checks) ------------------------------

    def projects_list():
        pname = "rl" + secrets.token_hex(4)
        web.api("/api/projects", {"action": "create", "project": {"name": pname, "title": pname, "description": "",
                                                                   "color": "", "instructions": "", "git_url": ""}})
        s, b = call("GET", "projects_list")
        names = [p.get("name") for p in b.get("projects", [])] if isinstance(b, dict) else []
        return s == 200 and pname in names, f"{s} listed={pname in names}"

    def project_create():
        title = "rl " + secrets.token_hex(4)
        s, b = call("POST", "project_create", {"title": title})
        status, body = web.api("/api/projects", {"action": "list"})
        titles = [p.get("title") for p in (body.get("data") or [])] if isinstance(body, dict) else []
        return s == 200 and title in titles, f"{s} in_a0={title in titles}"

    def chat_stop():
        cid = f.chat()
        s, b = call("POST", "chat_stop", {"context_id": cid})
        return ok(s, b, stopped=False)                               # nothing runs in a new chat

    def attachment_upload():
        cid, data = f.chat(), secrets.token_bytes(2048)
        s, r = raw("POST", f"attachment_upload?context_id={cid}&filename=rl.bin", data,
                   {"Content-Type": "application/octet-stream"})
        try:
            b = json.loads(r)
        except ValueError:
            b = {}
        return ok(s, b, size=2048, sha256=hashlib.sha256(data).hexdigest())

    def attachment_get():
        cid, data = f.chat(), b"route lines file"
        stored = f.file_in_chat(cid, data)
        s, got = raw("GET", f"attachment_get?context_id={cid}&name={stored}")
        return s == 200 and got == data, f"{s} {got[:40]!r}"

    def socket():
        cid = f.chat()
        r = run_probe(door, name, [{"op": "connect", "id": "s"},
                                   {"op": "hello", "id": "s", "data": {"key": key, "contract": "1.0"}},
                                   {"op": "subscribe", "id": "s", "data": {"context_id": cid}},
                                   {"op": "sleep", "s": 1}])
        rec = r.get("s", {})
        h, sub = ack(rec, "hello") or {}, ack(rec, "subscribe") or {}
        return h.get("ok") is True and sub.get("ok") is True, f"hello={h} subscribe={sub}"

    # ---- Stage 4 routes --------------------------------------------------------------------------

    def tasks_list():
        uuid = f.task()
        s, b = call("GET", "tasks_list")
        ids = [t.get("uuid") for t in b.get("tasks", [])] if isinstance(b, dict) else []
        return s == 200 and bool(uuid) and uuid in ids, f"{s} {uuid} listed={uuid in ids}"

    def task_get():
        uuid = f.task()
        s, b = call("GET", f"task_get?task_id={uuid}")
        return s == 200 and (b.get("task") or {}).get("uuid") == uuid if isinstance(b, dict) else False, f"{s}"

    def task_create():
        s, b = call("POST", "task_create", {"name": "rl create", "prompt": "noop",
                                             "schedule": {"minute": "0", "hour": "0", "day": "1", "month": "1", "weekday": "*"}})
        uuid = (b.get("task") or {}).get("uuid", "") if isinstance(b, dict) else ""
        return s == 200 and uuid in f.core_task_ids(), f"{s} {uuid}"

    def task_delete():
        uuid = f.task()
        s, b = call("POST", "task_delete", {"task_id": uuid})
        return s == 200 and bool(uuid) and uuid not in f.core_task_ids(), f"{s} {uuid}"

    def task_run():
        uuid = f.task()
        s, b = call("POST", "task_run", {"task_id": uuid})
        return s == 200 and isinstance(b, dict) and (b.get("task") or {}).get("uuid") == uuid, f"{s} {str(b)[:100]}"

    def task_enable():
        uuid = f.task()
        web.api("/api/plugins/_scheduler/scheduler_task_update", {"task_id": uuid, "state": "disabled"})
        s, b = call("POST", "task_enable", {"task_id": uuid})
        return s == 200 and (b.get("task") or {}).get("state") == "idle" if isinstance(b, dict) else False, f"{s}"

    def task_disable():
        uuid = f.task()
        s, b = call("POST", "task_disable", {"task_id": uuid})
        return s == 200 and (b.get("task") or {}).get("state") == "disabled" if isinstance(b, dict) else False, f"{s}"

    def client_info():
        k = f.key()
        s, b = call("POST", "client_info", {"tz": "Europe/Prague"}, k=k)
        stored = json.loads(door.sql(name, "SELECT tz FROM device_tz WHERE device_id=?", k.split(".")[0]) or "[]")
        return s == 200 and stored == [["Europe/Prague"]], f"{s} {stored}"

    def files_get():
        data = "route lines " + secrets.token_hex(4)
        door.in_container(name, "sh", "-c", f"mkdir -p /a0/usr/workdir/rl && printf '%s' '{data}' > /a0/usr/workdir/rl/f.txt")
        s, got = raw("GET", "files_get?path=/a0/usr/workdir/rl/f.txt")
        return s == 200 and got == data.encode(), f"{s} {got[:40]!r}"

    # A turn started by an earlier line (chat_send, task_run) may end while these run and add one more
    # row to EVERY phone, this key too. So each inbox line checks the rows it planted, never "exactly N".
    def one(statement, *params):
        return json.loads(door.sql(name, statement, *params) or "[[null]]")[0][0]

    def inbox_list():
        k = f.key()
        ids = f.rows(k, 2)
        s, b = call("GET", "inbox_list", k=k)
        got = {i.get("id") for i in b.get("items", [])} if isinstance(b, dict) else set()
        mine = one(f"SELECT COUNT(*) FROM inbox WHERE device_id=? AND id IN ({','.join('?' * len(got)) or 'NULL'})",
                   k.split(".")[0], *got)
        return s == 200 and set(ids) <= got and mine == len(got), f"{s} listed={len(got)} planted={len(ids)} own={mine}"

    def inbox_unread_count():
        k = f.key()
        f.rows(k, 3)
        s, b = call("GET", "inbox_unread_count", k=k)
        n = b.get("unread") if isinstance(b, dict) else None
        return s == 200 and isinstance(n, int) and n >= 3, f"{s} unread={n}"

    def inbox_mark_read():
        k = f.key()
        ids = f.rows(k, 2)
        s, b = call("POST", "inbox_mark_read", {"ids": ids[:1]}, k=k)
        first = one("SELECT read_at IS NOT NULL FROM inbox WHERE id=?", ids[0])
        second = one("SELECT read_at IS NULL FROM inbox WHERE id=?", ids[1])
        good, d = ok(s, b, changed=1)
        return good and first == 1 and second == 1, f"{d} marked={first} other_unread={second}"

    def inbox_delete():
        k = f.key()
        ids = f.rows(k, 2)
        s, b = call("POST", "inbox_delete", {"ids": ids[:1]}, k=k)
        gone = one("SELECT COUNT(*) FROM inbox WHERE id=?", ids[0]) == 0
        kept = one("SELECT COUNT(*) FROM inbox WHERE id=?", ids[1]) == 1
        good, d = ok(s, b, deleted=1)
        return good and gone and kept, f"{d} gone={gone} kept={kept}"

    table = {("GET", "health"): health, ("POST", "pair"): pair, ("GET", "session"): session,
             ("POST", "unpair"): unpair, ("GET", "chats_list"): chats_list, ("POST", "chat_create"): chat_create,
             ("POST", "chat_delete"): chat_delete, ("GET", "chat_history"): chat_history,
             ("POST", "chat_send"): chat_send, ("POST", "chat_intervene"): chat_intervene,
             ("POST", "chat_pause"): chat_pause, ("POST", "chat_stop"): chat_stop,
             ("GET", "chat_info"): chat_info, ("POST", "chat_update"): chat_update,
             ("POST", "chat_compact"): chat_compact,
             ("GET", "projects_list"): projects_list, ("POST", "project_create"): project_create,
             ("POST", "attachment_upload"): attachment_upload, ("GET", "attachment_get"): attachment_get,
             ("GET", "tasks_list"): tasks_list, ("GET", "task_get"): task_get, ("POST", "task_create"): task_create,
             ("POST", "task_delete"): task_delete, ("POST", "task_run"): task_run,
             ("POST", "task_enable"): task_enable, ("POST", "task_disable"): task_disable,
             ("POST", "client_info"): client_info, ("GET", "files_get"): files_get,
             ("GET", "inbox_list"): inbox_list, ("GET", "inbox_unread_count"): inbox_unread_count,
             ("POST", "inbox_mark_read"): inbox_mark_read, ("POST", "inbox_delete"): inbox_delete}

    routes = contract_routes()
    for method, route in sorted(routes, key=lambda r: r[1]):
        fn = table.get((method, route))
        if fn is None:
            door.record(f"route: {method} {route}", False, "CONTRACT.md names it; the route table has no line for it")
            continue
        try:
            good, detail = fn()
        except Exception as e:                                       # one line's error never stops the others
            good, detail = False, f"{type(e).__name__}: {e}"
        door.record(f"route: {method} {route}", good, detail)
    good, detail = socket()
    door.record("route: WS /ws hello + subscribe", good, detail)
    extra = sorted(f"{m} {r}" for m, r in set(table) - routes)
    door.record("route: every line of the route table is a route of CONTRACT.md", not extra, f"not in CONTRACT.md: {extra}")
