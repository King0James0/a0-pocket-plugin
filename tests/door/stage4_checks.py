"""Stage 4 door checks (plan P2b + P4): tasks, the per-key time zone, files_get, the what-is-new
list and the run hooks. Called from door_gate.run_checks after chat_checks, with the door_gate
module as `door` (it runs as __main__). Needs the stub model ON (chat_checks leaves it on) and phones D, C.
Every refusal has a CONTROL that is served.
"""

from __future__ import annotations

import json
import time
import urllib.parse

SCHED = "/api/plugins/_scheduler/scheduler_tasks_list"
DAILY = {"minute": "0", "hour": "3", "day": "*", "month": "*", "weekday": "*"}


def _rows(door, name, statement, *params) -> list:
    try:
        return json.loads(door.sql(name, statement, *params) or "[]")
    except ValueError:
        return []


def _web_tasks(web) -> dict:
    status, body = web.api(SCHED, {})
    tasks = body.get("tasks", []) if isinstance(body, dict) else []
    return {t.get("uuid"): t for t in tasks if isinstance(t, dict)}


def _wait(fn, seconds: float, step: float = 0.5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = fn()
        if value:
            return value
        time.sleep(step)
    return None


def _task_state(door, base, key, uuid) -> str:
    s, b = door.phone(base, "GET", f"/task_get?task_id={uuid}", key=key)
    return b.get("task", {}).get("state", "") if s == 200 and isinstance(b, dict) else ""


def _chat_idle(door, base, key, cid) -> bool:
    s, b = door.phone(base, "GET", f"/chat_history?context_id={cid}", key=key)
    return s == 200 and isinstance(b, dict) and b.get("running") is False and bool(b.get("messages"))


def _set_setting(web, key, value) -> bool:
    """The whole settings back with one key changed (api/settings_set.py builds a full Settings)."""
    status, body = web.api("/api/settings_get", {})
    current = body.get("settings", body) if isinstance(body, dict) else None
    if not isinstance(current, dict) or key not in current:
        return False
    current[key] = value
    status, out = web.api("/api/settings_set", {"settings": current})
    return status == 200


def _get_setting(web, key):
    status, body = web.api("/api/settings_get", {})
    current = body.get("settings", body) if isinstance(body, dict) else {}
    return current.get(key) if isinstance(current, dict) else None


def stage4_checks(base: str, name: str, web, keys: dict, door) -> None:
    key_d, key_c = keys.get("D", ""), keys.get("C", "")
    if not key_d or not key_c:
        door.record("stage 4: two paired phones are left from the earlier checks", False, str(list(keys)))
        return
    dev_d, dev_c = key_d.split(".")[0], key_c.split(".")[0]
    uuid = task_checks(base, name, web, key_d, key_c, dev_d, door)
    inbox_checks(base, name, web, key_d, key_c, dev_d, dev_c, uuid, door)
    files_checks(base, name, web, key_d, door)


# ---- tasks ---------------------------------------------------------------------------------

def task_checks(base, name, web, key_d, key_c, dev_d, door) -> str:
    record, phone, err_code = door.record, door.phone, door.err_code
    s, b = phone(base, "POST", "/client_info", body={"tz": "Mars/Olympus"}, key=key_d)
    stored = _rows(door, name, "SELECT tz FROM device_tz WHERE device_id=?", dev_d)
    record("tz: an unknown time zone is 400 bad_timezone and nothing is stored",
           s == 400 and err_code(b) == "bad_timezone" and stored == [], f"{s} {stored}")
    s, b = phone(base, "POST", "/client_info", body={"tz": "Europe/Prague"}, key=key_d)
    stored = _rows(door, name, "SELECT tz FROM device_tz WHERE device_id=?", dev_d)
    record("tz: CONTROL Europe/Prague is stored for THIS phone only",
           s == 200 and stored == [["Europe/Prague"]], f"{s} {stored}")

    s0, c0 = phone(base, "POST", "/task_create", body={"name": "door C before", "prompt": "p", "schedule": DAILY}, key=key_c)
    before = _web_tasks(web)
    s, b = phone(base, "POST", "/task_create", body={"name": "door task D", "prompt": "say hi", "schedule": DAILY}, key=key_d)
    uuid = b.get("task", {}).get("uuid", "") if isinstance(b, dict) else ""
    after = _web_tasks(web)
    s1, c1 = phone(base, "POST", "/task_create", body={"name": "door C after", "prompt": "p", "schedule": DAILY}, key=key_c)
    tz_d = after.get(uuid, {}).get("schedule", {}).get("timezone")
    tz_c0 = (c0.get("task", {}).get("schedule") or {}).get("timezone") if isinstance(c0, dict) else None
    tz_c1 = (c1.get("task", {}).get("schedule") or {}).get("timezone") if isinstance(c1, dict) else None
    record("tasks: a task made on the phone is in Agent Zero's own scheduler list (CONTROL: not before)",
           s == 200 and bool(uuid) and uuid not in before and uuid in after, f"{s} {uuid} {str(b)[:120]}")
    record("tasks: it runs in the phone's zone; Agent Zero's own zone is unchanged (a phone with no zone gets the same zone before and after)",
           tz_d == "Europe/Prague" and s0 == 200 and s1 == 200 and tz_c0 == tz_c1 and tz_c0 != "Europe/Prague",
           f"D={tz_d} C before={tz_c0} after={tz_c1}")

    n = len(after)
    s, b = phone(base, "POST", "/task_create", body={"name": "bad", "prompt": "p", "schedule": {**DAILY, "minute": "99"}}, key=key_d)
    record("tasks: a bad cron field is 400 bad_schedule and no task is made",
           s == 400 and err_code(b) == "bad_schedule" and len(_web_tasks(web)) == n + 1, f"{s} {err_code(b)}")

    chats_before = len(phone(base, "GET", "/chats_list", key=key_d)[1].get("chats", []))
    codes = []
    for method, route, body in (("GET", "/task_get?task_id=nope000", None), ("POST", "/task_run", {"task_id": "nope000"}),
                                ("POST", "/task_enable", {"task_id": "nope000"}), ("POST", "/task_disable", {"task_id": "nope000"}),
                                ("POST", "/task_delete", {"task_id": "nope000"})):
        st, bb = phone(base, method, route, body=body, key=key_d)
        codes.append((route.split("?")[0], st, err_code(bb)))
    chats_after = phone(base, "GET", "/chats_list", key=key_d)[1].get("chats", [])
    record("tasks: an unknown task ID is 404 task_not_found on all 5 routes, and no chat is made",
           all(st == 404 and c == "task_not_found" for _, st, c in codes) and len(chats_after) == chats_before, str(codes))
    record("tasks: the task's own chat is NOT in chats_list (CONTROL: it exists in Agent Zero)",
           uuid not in [c["id"] for c in chats_after] and uuid in after, uuid)

    made = web.api("/api/plugins/_scheduler/scheduler_task_create",       # core: no schedule = an ad-hoc task
                   {"name": "door adhoc", "system_prompt": "door system", "prompt": "door secret prompt",
                    "token": "doortoken4242"})[1]
    core_task = (made.get("task") or {}) if isinstance(made, dict) else {}
    adhoc = core_task.get("uuid", "")
    item = {t.get("uuid"): t for t in phone(base, "GET", "/tasks_list", key=key_d)[1].get("tasks", [])}.get(adhoc, {})
    got = phone(base, "GET", f"/task_get?task_id={adhoc}", key=key_d)[1]
    full_t = (got.get("task") or {}) if isinstance(got, dict) else {}
    record("tasks: tasks_list and task_get never carry an ad-hoc task's token; the prompt is in task_get only "
           "(CONTROL: core made it with that token)",
           core_task.get("token") == "doortoken4242" and bool(item) and not {"token", "prompt", "system_prompt", "last_result"} & set(item)
           and full_t.get("prompt") == "door secret prompt" and "doortoken4242" not in json.dumps([item, full_t]),
           f"{adhoc} list keys={sorted(item)} get token={'token' in full_t}")
    phone(base, "POST", "/task_delete", body={"task_id": adhoc}, key=key_d)

    s, b = phone(base, "POST", "/task_disable", body={"task_id": uuid}, key=key_d)
    s2, b2 = phone(base, "POST", "/task_run", body={"task_id": uuid}, key=key_d)
    record("tasks: a turned-off task is 409 task_disabled on run",
           s == 200 and b.get("task", {}).get("state") == "disabled" and s2 == 409 and err_code(b2) == "task_disabled",
           f"{s} {s2} {err_code(b2)}")
    s, b = phone(base, "POST", "/task_enable", body={"task_id": uuid}, key=key_d)
    record("tasks: CONTROL task_enable turns it on again (idle)",
           s == 200 and b.get("task", {}).get("state") == "idle", f"{s} {str(b)[:100]}")
    return uuid


# ---- the what-is-new list --------------------------------------------------------------------

def inbox_checks(base, name, web, key_d, key_c, dev_d, dev_c, uuid, door) -> None:
    record, phone, err_code = door.record, door.phone, door.err_code

    def count(dev, where, *params) -> int:
        r = _rows(door, name, f"SELECT COUNT(*) FROM inbox WHERE device_id=? AND {where}", dev, *params)
        return r[0][0] if r else -1

    # 1. a run started by the phone -> exactly one task_result per phone, no task_no_result
    door.stub_set(name, "fast")
    s, b = phone(base, "POST", "/task_run", body={"task_id": uuid}, key=key_d)
    _wait(lambda: _task_state(door, base, key_d, uuid) == "running", 10, 0.2)
    done = _wait(lambda: _task_state(door, base, key_d, uuid) == "idle", 60)
    phone(base, "GET", "/inbox_list", key=key_d)
    res = (count(dev_d, "task_uuid=? AND kind='task_result'", uuid), count(dev_c, "task_uuid=? AND kind='task_result'", uuid))
    nores = count(dev_d, "task_uuid=? AND kind='task_no_result'", uuid)
    record("inbox: a task run gives exactly ONE task_result row per phone (CONTROL: no task_no_result row)",
           s == 200 and bool(done) and res == (1, 1) and nores == 0, f"{s} done={done} rows={res} no_result={nores}")

    # 2. a chat reply -> exactly one reply row per phone
    s, b = phone(base, "POST", "/chat_send", body={"text": "door inbox reply"}, key=key_d)
    cid = b.get("context_id", "") if isinstance(b, dict) else ""
    idle = _wait(lambda: _chat_idle(door, base, key_d, cid), 60)
    res = (count(dev_d, "context_id=? AND kind='reply'", cid), count(dev_c, "context_id=? AND kind='reply'", cid))
    record("inbox: a chat reply gives exactly ONE reply row per phone", s == 200 and bool(idle) and res == (1, 1),
           f"{s} idle={idle} rows={res}")

    # 3. a sub-agent's end -> no row (the stub's "sub" mode: call_subordinate, then the main reply)
    door.stub_set(name, "sub")
    turns0 = len(door.stub_turns(name))
    s, b = phone(base, "POST", "/chat_send", body={"text": "door inbox delegate"}, key=key_d)
    sub_cid = b.get("context_id", "") if isinstance(b, dict) else ""
    idle = _wait(lambda: _chat_idle(door, base, key_d, sub_cid), 90)
    chat_calls = [t for t in door.stub_turns(name)[turns0:] if t.get("stream")]
    rows = _rows(door, name, "SELECT preview FROM inbox WHERE device_id=? AND context_id=?", dev_d, sub_cid)
    record("inbox: a turn with a sub-agent gives ONE row, the top agent's (CONTROL: the stub served 3 chat calls)",
           bool(idle) and len(chat_calls) >= 3 and len(rows) == 1 and "after the sub-agent" in rows[0][0],
           f"idle={idle} calls={len(chat_calls)} rows={rows}")
    door.stub_set(name, "fast")

    # 4. a cancelled run -> one task_no_result row at the next read
    door.stub_set(name, "slow")
    phone(base, "POST", "/task_run", body={"task_id": uuid}, key=key_d)
    running = _wait(lambda: _task_state(door, base, key_d, uuid) == "running", 10, 0.2)
    s_run, b_run = phone(base, "POST", "/task_run", body={"task_id": uuid}, key=key_d)
    s_en, b_en = phone(base, "POST", "/task_enable", body={"task_id": uuid}, key=key_d)
    still = _task_state(door, base, key_d, uuid)
    record("tasks: task_run and task_enable on a RUNNING task are 409 task_busy, and it keeps running (CONTROL: it was running)",
           bool(running) and (s_run, err_code(b_run)) == (409, "task_busy") and (s_en, err_code(b_en)) == (409, "task_busy")
           and still == "running", f"running={running} run={s_run} {err_code(b_run)} enable={s_en} {err_code(b_en)} now={still}")
    noted = _wait(lambda: _rows(door, name, "SELECT run_key FROM runs WHERE task_uuid=? AND ended=0", uuid), 10, 0.2)
    web.api("/api/chat_reset", {"context": uuid})          # core: cancels the task's run (api/chat_reset.py)
    _wait(lambda: _task_state(door, base, key_d, uuid) == "idle", 20)
    s_unread, b_unread = phone(base, "GET", "/inbox_unread_count", key=key_c)
    nores = (count(dev_d, "task_uuid=? AND kind='task_no_result'", uuid), count(dev_c, "task_uuid=? AND kind='task_no_result'", uuid))
    res = count(dev_d, "task_uuid=? AND kind='task_result'", uuid)
    runs = _rows(door, name, "SELECT run_key, ended FROM runs WHERE task_uuid=?", uuid)
    kinds = _rows(door, name, "SELECT device_id, kind, source_key FROM inbox WHERE task_uuid=?", uuid)
    record("inbox: a run cancelled mid-way gives ONE task_no_result row per phone (CONTROL: still one task_result; "
           "the start hook noted the run before the cancel)",
           bool(running) and bool(noted) and nores == (1, 1) and res == 1,
           f"running={running} noted={noted} state={_task_state(door, base, key_d, uuid)} unread={s_unread} "
           f"{str(b_unread)[:120]} no_result={nores} result={res} runs={runs} inbox={kinds}")
    door.stub_set(name, "fast")

    # 4c. the end state a chat reset leaves about half the time: the run is gone, tasks.json says RUNNING
    stuck_run(base, name, web, key_d, key_c, dev_d, dev_c, uuid, door, count)

    # 4d. deleting ONE running task leaves another running task alone
    delete_one_of_two(base, name, key_d, dev_d, dev_c, uuid, door, count)

    # 5. each phone sees and changes only its own rows
    s, mine = phone(base, "GET", "/inbox_list?limit=100", key=key_d)
    d_ids = {r[0] for r in _rows(door, name, "SELECT id FROM inbox WHERE device_id=?", dev_d)}
    c_ids = [r[0] for r in _rows(door, name, "SELECT id FROM inbox WHERE device_id=?", dev_c)]
    listed = {i["id"] for i in mine.get("items", [])} if isinstance(mine, dict) else set()
    record("inbox HR11: inbox_list holds exactly this phone's rows", s == 200 and listed == d_ids and bool(listed),
           f"{len(listed)} vs {len(d_ids)}")
    s, b = phone(base, "POST", "/inbox_delete", body={"ids": c_ids[:5]}, key=key_d)
    c_left = len(_rows(door, name, "SELECT id FROM inbox WHERE device_id=?", dev_c))
    s2, b2 = phone(base, "POST", "/inbox_delete", body={"ids": [sorted(d_ids)[0]]}, key=key_d)
    record("inbox HR11: another phone's ids delete nothing (CONTROL: an own id deletes 1)",
           s == 200 and b.get("deleted") == 0 and c_left == len(c_ids) and s2 == 200 and b2.get("deleted") == 1,
           f"{b} c_left={c_left}/{len(c_ids)} {b2}")
    c_unread = phone(base, "GET", "/inbox_unread_count", key=key_c)[1].get("unread")
    phone(base, "POST", "/inbox_mark_read", body={"all": True}, key=key_d)
    d_unread = phone(base, "GET", "/inbox_unread_count", key=key_d)[1].get("unread")
    c_unread2 = phone(base, "GET", "/inbox_unread_count", key=key_c)[1].get("unread")
    record("inbox HR11: mark all read changes only this phone (CONTROL: its own count is 0)",
           d_unread == 0 and isinstance(c_unread, int) and c_unread > 0 and c_unread2 == c_unread,
           f"D={d_unread} C {c_unread}->{c_unread2}")
    s, b = phone(base, "POST", "/inbox_delete", body={"ids": []}, key=key_d)
    record("inbox: an empty ids list is 400 bad_request", s == 400 and err_code(b) == "bad_request", f"{s}")
    s, p1 = phone(base, "GET", "/inbox_list?limit=2", key=key_d)
    ids1 = [i["id"] for i in p1.get("items", [])] if isinstance(p1, dict) else []
    cur = [r[0] for r in _rows(door, name, "SELECT id FROM inbox WHERE device_id=? ORDER BY id DESC", dev_d)]
    s2, p2 = phone(base, "GET", f"/inbox_list?limit=2&before_id={ids1[-1] if ids1 else 0}", key=key_d)
    ids2 = [i["id"] for i in p2.get("items", [])] if isinstance(p2, dict) else []
    record("inbox: before_id pages back, newest first, with no overlap (CONTROL: the phone has 3 or more rows)",
           len(cur) >= 3 and s == 200 and s2 == 200 and ids1 == cur[:2] and ids2 == cur[2:4], f"rows={len(cur)} {ids1} {ids2}")

    # 6. a removed phone takes its rows with it
    code = door.make_code(web)
    s, b = door.pair(base, code, "door phone F")
    key_f = door.full_key(b)
    dev_f = key_f.split(".")[0]
    s, b = phone(base, "POST", "/chat_send", body={"text": "door inbox for F"}, key=key_d)
    f_cid = b.get("context_id", "") if isinstance(b, dict) else ""
    _wait(lambda: _chat_idle(door, base, key_d, f_cid), 60)
    had = count(dev_f, "1=1")
    web.api(door.PAGE, {"action": "remove", "device_id": dev_f})
    record("inbox: a removed phone's rows are deleted with it (CONTROL: it had rows; D keeps its own)",
           had >= 1 and count(dev_f, "1=1") == 0 and count(dev_d, "1=1") >= 1, f"had={had}")

    # 7. the task delete while running: 200, gone from Agent Zero, a task_no_result row
    door.stub_set(name, "slow")
    phone(base, "POST", "/task_run", body={"task_id": uuid}, key=key_d)
    running = _wait(lambda: _task_state(door, base, key_d, uuid) == "running", 10, 0.2)
    before = count(dev_d, "task_uuid=? AND kind='task_no_result'", uuid)
    s, b = phone(base, "POST", "/task_delete", body={"task_id": uuid}, key=key_d)
    phone(base, "GET", "/tasks_list", key=key_d)
    after = count(dev_d, "task_uuid=? AND kind='task_no_result'", uuid)
    record("tasks: task_delete while RUNNING is 200; the task is gone from Agent Zero; one more task_no_result row",
           bool(running) and s == 200 and uuid not in _web_tasks(web) and after == before + 1,
           f"running={running} {s} rows {before}->{after}")
    door.stub_set(name, "fast")

    # 8. a run that FAILS -> one task_no_result row with Agent Zero's "ERROR: ..." text, and the end hook skips it quietly
    def hook_errors() -> int:
        got = door.docker("logs", name, timeout=60)
        return (got.stdout + got.stderr).count("[a0_pocket] reply-end hook:")

    door.stub_set(name, "error")
    s, b = phone(base, "POST", "/task_create", body={"name": "door error task", "prompt": "fail", "schedule": DAILY}, key=key_d)
    t_err = b.get("task", {}).get("uuid", "") if isinstance(b, dict) else ""
    errs0 = hook_errors()
    phone(base, "POST", "/task_run", body={"task_id": t_err}, key=key_d)
    failed = _wait(lambda: _task_state(door, base, key_d, t_err) == "error", 60)
    phone(base, "GET", "/inbox_unread_count", key=key_d)
    rows = _rows(door, name, "SELECT kind, preview FROM inbox WHERE device_id=? AND task_uuid=?", dev_d, t_err)
    new_errs = hook_errors() - errs0
    door.stub_set(name, "fast")
    phone(base, "POST", "/task_delete", body={"task_id": t_err}, key=key_d)
    record("inbox: a run that fails gives ONE task_no_result row with Agent Zero's ERROR text, and the end hook logs "
           "no error (CONTROL: the task is in state error)",
           s == 200 and bool(failed) and len(rows) == 1 and rows[0][0] == "task_no_result"
           and str(rows[0][1]).startswith("ERROR") and new_errs == 0, f"failed={failed} rows={rows} hook errors +{new_errs}")

    # 9. the caps on one real row: title 80, preview 300
    door.stub_set(name, "long")
    s, b = phone(base, "POST", "/task_create", body={"name": "door long name " + "n" * 150, "prompt": "say hi",
                                                       "schedule": DAILY}, key=key_d)
    t_long = b.get("task", {}).get("uuid", "") if isinstance(b, dict) else ""
    phone(base, "POST", "/task_run", body={"task_id": t_long}, key=key_d)
    done = _wait(lambda: count(dev_d, "task_uuid=? AND kind='task_result'", t_long) == 1
                 and _task_state(door, base, key_d, t_long) == "idle", 60)
    got = phone(base, "GET", f"/task_get?task_id={t_long}", key=key_d)[1]
    result_len = len((got.get("task") or {}).get("last_result") or "") if isinstance(got, dict) else 0
    lens = _rows(door, name, "SELECT length(title), length(preview) FROM inbox WHERE device_id=? AND task_uuid=?", dev_d, t_long)
    door.stub_set(name, "fast")
    phone(base, "POST", "/task_delete", body={"task_id": t_long}, key=key_d)
    record("inbox: a row's title is cut to 80 and its preview to 300 (CONTROL: the name had 165 and the result over 300 characters)",
           s == 200 and bool(done) and result_len > 300 and lens == [[80, 300]], f"done={done} result={result_len} lens={lens}")

    # 10. at most KEEP (500) rows per phone. Runs LAST: the prune also removes D's older real rows.
    _rows(door, name, "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 500) "
                      "INSERT INTO inbox(device_id, kind, context_id, task_uuid, title, preview, source_key, created_at) "
                      "SELECT ?, 'reply', 'door-keep', NULL, 'keep', 'keep', 'door-keep-' || i, 0 FROM n", dev_d)
    planted = count(dev_d, "1=1")
    s, b = phone(base, "POST", "/chat_send", body={"text": "door inbox keep"}, key=key_d)
    k_cid = b.get("context_id", "") if isinstance(b, dict) else ""
    _wait(lambda: _chat_idle(door, base, key_d, k_cid), 60)
    kept = count(dev_d, "1=1")
    newest = _rows(door, name, "SELECT context_id FROM inbox WHERE device_id=? ORDER BY id DESC LIMIT 1", dev_d)
    _rows(door, name, "DELETE FROM inbox WHERE source_key LIKE 'door-keep-%'")
    record("inbox: a phone keeps at most 500 rows, the newest (CONTROL: it had over 500 before the event)",
           planted > 500 and kept == 500 and newest == [[k_cid]], f"planted={planted} kept={kept} newest={newest}")


TASKS_FILE = "/a0/usr/scheduler/tasks.json"       # get_abs_path(SCHEDULER_FOLDER = "usr/scheduler", "tasks.json")
STUCK_FIXTURE = r'''
import json, sys
path, uuid = sys.argv[1], sys.argv[2]
data = json.load(open(path))
hit = [t for t in data["tasks"] if t.get("uuid") == uuid]
for t in hit:
    t["state"] = "running"
json.dump(data, open(path, "w"))
print(len(hit))
'''
READ_STATE = r'''
import json, sys
print(next((t["state"] for t in json.load(open(sys.argv[1]))["tasks"] if t.get("uuid") == sys.argv[2]), ""))
'''


def delete_one_of_two(base, name, key_d, dev_d, dev_c, uuid, door, count) -> None:
    """Every scheduler run shares ONE loop (task_scheduler.py: DeferredTask(thread_name="TaskScheduler")),
    and kill(terminate_thread=True) drains every task on it. So task_delete of one running task must cancel
    only that run. CONTROL: both tasks were running before the delete, and the deleted one is gone."""
    record, phone = door.record, door.phone
    door.stub_set(name, "slow")
    s, b = phone(base, "POST", "/task_create",
                 body={"name": "door other task", "prompt": "say hi", "schedule": DAILY}, key=key_d)
    other = b.get("task", {}).get("uuid", "") if isinstance(b, dict) else ""
    res0 = (count(dev_d, "task_uuid=? AND kind='task_result'", uuid), count(dev_c, "task_uuid=? AND kind='task_result'", uuid))
    phone(base, "POST", "/task_run", body={"task_id": uuid}, key=key_d)
    phone(base, "POST", "/task_run", body={"task_id": other}, key=key_d)
    both = _wait(lambda: _task_state(door, base, key_d, uuid) == "running"
                 and _task_state(door, base, key_d, other) == "running", 15, 0.2)
    noted = _wait(lambda: _rows(door, name, "SELECT run_key FROM runs WHERE task_uuid=? AND ended=0", uuid), 10, 0.2)
    run_key = noted[-1][0] if noted else ""
    s_del, _ = phone(base, "POST", "/task_delete", body={"task_id": other}, key=key_d)
    idle = _wait(lambda: _task_state(door, base, key_d, uuid) == "idle", 60)
    phone(base, "GET", "/inbox_unread_count", key=key_d)
    res1 = (count(dev_d, "task_uuid=? AND kind='task_result'", uuid), count(dev_c, "task_uuid=? AND kind='task_result'", uuid))
    rows = _rows(door, name, "SELECT kind FROM inbox WHERE source_key=? ORDER BY device_id", run_key)
    listed = phone(base, "GET", "/tasks_list", key=key_d)[1]
    gone = isinstance(listed, dict) and other not in {t.get("uuid") for t in listed.get("tasks", [])}
    door.stub_set(name, "fast")
    record("tasks: deleting ONE running task leaves another running task alone: it ends with ONE task_result row per "
           "phone and goes idle (CONTROL: both were running; the deleted one is gone)",
           bool(other) and bool(both) and bool(run_key) and s_del == 200 and gone and bool(idle)
           and res1 == (res0[0] + 1, res0[1] + 1) and rows == [["task_result"], ["task_result"]],
           f"other={bool(other)} both_running={bool(both)} run_key={bool(run_key)} delete={s_del} gone={gone} "
           f"idle={bool(idle)} result {res0}->{res1} rows_of_its_run={rows}")


def stuck_run(base, name, web, key_d, key_c, dev_d, dev_c, uuid, door, count) -> None:
    """A run that is gone while tasks.json still says RUNNING (a chat reset cancels the scheduler's shielded
    IDLE write about half the time, measured on 2.16's defer.py) gives ONE task_no_result row per phone,
    and the task is idle and runs again. A door fixture writes that end state, so the record does not depend
    on the race. CONTROL: the file said running just before the phone's read."""
    record, phone, err_code = door.record, door.phone, door.err_code
    door.stub_set(name, "slow")
    phone(base, "POST", "/task_run", body={"task_id": uuid}, key=key_d)
    running = _wait(lambda: _task_state(door, base, key_d, uuid) == "running", 10, 0.2)
    noted = _wait(lambda: _rows(door, name, "SELECT run_key FROM runs WHERE task_uuid=? AND ended=0", uuid), 10, 0.2)
    key = noted[-1][0] if noted else ""                 # THIS run's row: an older open run cannot give the +1
    web.api("/api/chat_reset", {"context": uuid})       # returns after defer.kill drained the loop: the run is gone
    # no phone read between the reset and the fixture: every task read now writes the lost IDLE (tasks.scheduler)
    wrote = door.in_container(name, door.PY, "-", TASKS_FILE, uuid, stdin=STUCK_FIXTURE).stdout.strip()
    file_before = door.in_container(name, door.PY, "-", TASKS_FILE, uuid, stdin=READ_STATE).stdout.strip()
    s_unread, _ = phone(base, "GET", "/inbox_unread_count", key=key_c)
    after = (count(dev_d, "source_key=? AND kind='task_no_result'", key), count(dev_c, "source_key=? AND kind='task_no_result'", key))
    ended = _rows(door, name, "SELECT ended FROM runs WHERE run_key=?", key)
    state = _task_state(door, base, key_d, uuid)
    runs = _rows(door, name, "SELECT run_key, ended FROM runs WHERE task_uuid=?", uuid)
    kinds = _rows(door, name, "SELECT device_id, kind FROM inbox WHERE task_uuid=?", uuid)
    door.stub_set(name, "fast")
    s_again, b_again = phone(base, "POST", "/task_run", body={"task_id": uuid}, key=key_d)
    _wait(lambda: _task_state(door, base, key_d, uuid) == "idle", 60)
    record("inbox+tasks: a run gone while tasks.json still says RUNNING (a chat reset's lost IDLE write) gives ONE "
           "task_no_result row per phone, and the task is idle and runs again (CONTROL: the file said running before the read)",
           bool(running) and bool(noted) and wrote == "1" and file_before == "running" and s_unread == 200
           and after == (1, 1) and ended == [[1]] and state == "idle" and s_again == 200,
           f"running={running} key={key} wrote={wrote} file_before={file_before} state={state} "
           f"this run's no_result rows={after} ended={ended} runs={runs} inbox={kinds} run_again={s_again} {err_code(b_again)}")


# ---- files ----------------------------------------------------------------------------

def files_checks(base, name, web, key, door) -> None:
    record, phone, err_code = door.record, door.phone, door.err_code
    from chat_checks import _head                                # door_gate loaded it already (one copy)

    work = str(_get_setting(web, "workdir_path") or "/a0/usr/workdir")
    payload = "door file " + str(time.time())
    door.in_container(name, "sh", "-c", f"mkdir -p {work}/door4 && printf '%s' '{payload}' > {work}/door4/ok.txt"
                                        f" && ln -sfn /etc {work}/door4/etc-link")

    def get(path):
        return door.Http(base).call("GET", door.PREFIX + "/files_get?path=" + urllib.parse.quote(path, safe=""),
                                    None, {door.HEADER: "1.0", door.KEY_HEADER: key})

    s, got = get(f"{work}/door4/ok.txt")
    s2, got2 = get("door4/ok.txt")
    record("files: CONTROL a file in the work folder downloads, by absolute and by relative path, same bytes",
           s == 200 and got == payload.encode() and s2 == 200 and got2 == payload.encode(), f"{s} {s2}")
    door.in_container(name, "truncate", "-s", str(101 * 1024 * 1024), f"{work}/door4/mid.bin")        # sparse
    mid, mid_headers = _head(name, door, "/files_get?path=" + urllib.parse.quote(f"{work}/door4/mid.bin", safe=""), key)
    door.in_container(name, "rm", "-f", f"{work}/door4/mid.bin")
    record("files: a 101 MB file (over 0.1.0's 100 MB) is served with its full length",
           mid == 200 and mid_headers.get("content-length") == str(101 * 1024 * 1024),
           f"{mid} {mid_headers.get('content-length')}")
    door.in_container(name, "truncate", "-s", str(500 * 1024 * 1024 + 1), f"{work}/door4/big.bin")   # sparse
    s, raw = get(f"{work}/door4/big.bin")
    door.in_container(name, "rm", "-f", f"{work}/door4/big.bin")
    try:
        big_code = json.loads(raw).get("error", {}).get("code", "")
    except ValueError:
        big_code = ""
    record("files: a file over 500 MB is 413 file_too_large (CONTROL: the small file above was served)",
           s == 413 and big_code == "file_too_large", f"{s} {big_code}")
    status, headers = _head(name, door, "/files_get?path=" + urllib.parse.quote(f"{work}/door4/ok.txt", safe=""), key)
    record("files: a download carries X-Content-Type-Options nosniff (CONTROL: it is 200)",
           status == 200 and headers.get("x-content-type-options") == "nosniff", f"{status} {headers.get('x-content-type-options')}")
    probes = {
        "outside": "/etc/passwd",
        "dotdot": f"{work}/../../etc/passwd",
        "symlink": f"{work}/door4/etc-link/hostname",
        "missing outside": "/etc/door-nope",
        "nul": f"{work}/door4/ok.txt\x00.png",
        "own data": f"{door.DATA_DIR}/pocket.db",
    }
    out = {}
    for label, path in probes.items():
        st, raw = get(path)
        try:
            code = json.loads(raw).get("error", {}).get("code", "")
        except ValueError:
            code = ""
        out[label] = (st, code)
    record("files HR11: outside, .., a symlink out, a missing file outside, a NUL and pocket.db are each 403 path_forbidden",
           all(v == (403, "path_forbidden") for v in out.values()), str(out))
    s, raw = get(f"{work}/door4/missing.txt")
    s2, raw2 = get(f"{work}/door4")
    record("files: a missing file or a folder INSIDE the roots is 404 not_found",
           s == 404 and s2 == 404, f"{s} {s2}")

    other = "/a0/usr/door4-other"
    door.in_container(name, "sh", "-c", f"mkdir -p {other} && printf 'other' > {other}/o.txt")
    moved = _set_setting(web, "workdir_path", other)
    s, got = get(f"{other}/o.txt")
    s2, _ = get(f"{work}/door4/ok.txt")
    restored = _set_setting(web, "workdir_path", work)
    s3, _ = get(f"{work}/door4/ok.txt")
    record("files: the roots are read live: a new work folder is served and the old one is not (CONTROL: back after restore)",
           moved and s == 200 and got == b"other" and s2 == 403 and restored and s3 == 200, f"{moved} {s} {s2} {restored} {s3}")
    moved = _set_setting(web, "workdir_path", "/a0/usr")                 # a parent of the plugin's data
    s, _ = get(f"{door.DATA_DIR}/pocket.db")
    s2, _ = get(f"{other}/o.txt")
    restored = _set_setting(web, "workdir_path", work)
    s3, _ = get(f"{work}/door4/ok.txt")
    record("files HR11: a work folder that holds the plugin's data (/a0/usr) is dropped: pocket.db and a file under it are 403 "
           "(CONTROL: the work folder is served after restore)",
           moved and s == 403 and s2 == 403 and restored and s3 == 200, f"{moved} {s} {s2} {restored} {s3}")
