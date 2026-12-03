"""The what-is-new list (plan P4, DA10): rows that wait for the phone's next open.

One row PER PHONE, written at the moment the event happens (fan-out). So every read, mark and delete
is `WHERE device_id = ?` with the caller's own ID and nothing else (HR11).

Where rows come from (two plugin extension points, no Agent Zero file is changed, house rule 14):
- `_functions/agent/Agent/monologue/start`: a SCHEDULED run starts -> one open row in `runs`.
- `_functions/agent/Agent/monologue/end`: the top agent's monologue ends with a result ->
  a scheduled run: `task_result` (and the run is closed); a listed chat: `reply`.
A cancelled run raises CancelledError, which skips the end point; an error sets `exception`. Both
leave the run open, and `resolve_runs` turns an open run whose task no longer runs into one
`task_no_result` row the next time the list, the count or the tasks are read (plan P4).
Every caller reads the scheduler through tasks.scheduler(), which first writes the IDLE a chat reset can
lose (tasks.run_alive), so "not RUNNING" is enough here.

`UNIQUE(device_id, source_key)` + INSERT OR IGNORE: a run gives at most one row per phone, whichever
of the end hook and `resolve_runs` comes first.
"""

from __future__ import annotations

import time

from usr.plugins.a0_pocket.helpers import phone_api, store

RUN_KEY = "a0pocket_run"          # chat data: the open run of this chat's current monologue
PREVIEW = 300
TITLE = 80
KEEP = 500                        # newest rows kept per phone
RUN_DAYS = 7                      # closed runs kept this long (they only stop doubles)
NO_RESULT = "The run ended with no result."


def _fanout(con, kind: str, context_id: str, task_uuid: str | None, title: str, preview: str,
            source_key: str, now: float) -> None:
    devices = [r["id"] for r in con.execute("SELECT id FROM devices")]
    for d in devices:
        con.execute(
            "INSERT OR IGNORE INTO inbox(device_id, kind, context_id, task_uuid, title, preview, "
            "source_key, created_at) VALUES(?,?,?,?,?,?,?,?)",
            (d, kind, context_id, task_uuid, title[:TITLE], preview[:PREVIEW], source_key, now))
        con.execute("DELETE FROM inbox WHERE device_id=? AND id NOT IN "
                    "(SELECT id FROM inbox WHERE device_id=? ORDER BY id DESC LIMIT ?)", (d, d, KEEP))


# ---- writers (called from the two hooks, in asyncio.to_thread) -------------------------------

def run_started(run_key: str, task_uuid: str, context_id: str, title: str) -> None:
    with store.connect(write=True) as con:
        con.execute("INSERT OR IGNORE INTO runs(run_key, task_uuid, context_id, title, started_at, ended) "
                    "VALUES(?,?,?,?,?,0)", (run_key, task_uuid, context_id, title[:TITLE], time.time()))


def run_ended(run_key: str, result: str) -> None:
    with store.connect(write=True) as con:
        row = con.execute("SELECT * FROM runs WHERE run_key=? AND ended=0", (run_key,)).fetchone()
        if row is None:
            return
        _fanout(con, "task_result", row["context_id"], row["task_uuid"], row["title"], result,
                run_key, time.time())
        con.execute("UPDATE runs SET ended=1 WHERE run_key=?", (run_key,))


def reply_ended(context_id: str, name: str, log_guid: str, last_no: int, result: str) -> None:
    with store.connect(write=True) as con:
        _fanout(con, "reply", context_id, None, name or "Chat", result,
                f"reply:{context_id}:{log_guid}:{last_no}", time.time())


def resolve_runs(scheduler) -> int:
    """Close every open run whose task is not RUNNING any more (cancelled, failed, deleted). `scheduler`
    is a TaskScheduler the caller has just reloaded. Returns how many runs were closed."""
    from helpers.task_scheduler import TaskState

    closed = 0
    with store.connect(write=True) as con:
        now = time.time()
        con.execute("DELETE FROM runs WHERE ended=1 AND started_at < ?", (now - RUN_DAYS * 86400,))
        for row in con.execute("SELECT * FROM runs WHERE ended=0").fetchall():
            task = scheduler.get_task_by_uuid(row["task_uuid"])
            if task is not None and task.state == TaskState.RUNNING:
                continue
            text = NO_RESULT
            if task is not None and task.last_result and task.last_run \
                    and task.last_run.timestamp() >= row["started_at"]:
                text = task.last_result                       # an error run: on_error wrote "ERROR: ..."
            _fanout(con, "task_no_result", row["context_id"], row["task_uuid"], row["title"], text,
                    row["run_key"], now)
            con.execute("UPDATE runs SET ended=1 WHERE run_key=?", (row["run_key"],))
            closed += 1
    return closed


# ---- the phone's reads and writes (always this phone's rows only) -----------------------------

def _row(r) -> dict:
    return {"id": r["id"], "kind": r["kind"], "context_id": r["context_id"], "task_uuid": r["task_uuid"],
            "title": r["title"], "preview": r["preview"], "created_at": r["created_at"],
            "read": r["read_at"] is not None}


def unread(device_id: str) -> int:
    with store.connect() as con:
        return con.execute("SELECT COUNT(*) FROM inbox WHERE device_id=? AND read_at IS NULL",
                           (device_id,)).fetchone()[0]


def page(device_id: str, before_id: int | None, limit: int) -> list[dict]:
    with store.connect() as con:
        rows = con.execute(
            "SELECT * FROM inbox WHERE device_id=? AND id < ? ORDER BY id DESC LIMIT ?",
            (device_id, before_id if before_id is not None else 2 ** 62, limit)).fetchall()
    return [_row(r) for r in rows]


def ids_from(input: dict) -> list[int]:
    """The `ids` of a mark/delete call: 1 to 200 whole numbers (an empty list would build `IN ()`)."""
    ids = input.get("ids")
    if not isinstance(ids, list) or not 1 <= len(ids) <= 200 \
            or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
        raise phone_api.Refusal(400, "bad_request", "Send ids (a list of 1 to 200 row numbers) or all: true.")
    return ids


def _where(device_id: str, ids, everything: bool, context_id: str | None) -> tuple[str, list]:
    if everything:
        return "device_id=?", [device_id]
    if context_id:
        return "device_id=? AND context_id=?", [device_id, context_id]
    marks = ",".join("?" for _ in ids)
    return f"device_id=? AND id IN ({marks})", [device_id, *ids]


def mark_read(device_id: str, ids, everything: bool = False, context_id: str | None = None) -> int:
    where, args = _where(device_id, ids, everything, context_id)
    with store.connect(write=True) as con:
        return con.execute(f"UPDATE inbox SET read_at=? WHERE {where} AND read_at IS NULL",
                           [time.time(), *args]).rowcount


def delete(device_id: str, ids, everything: bool = False) -> int:
    where, args = _where(device_id, ids, everything, None)
    with store.connect(write=True) as con:
        return con.execute(f"DELETE FROM inbox WHERE {where}", args).rowcount
