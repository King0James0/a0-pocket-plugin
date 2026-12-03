"""Scheduler helpers shared by the phone's task routes (plan P2b).

Agent Zero's own scheduler (helpers/task_scheduler.py) does all the work; this file only maps it to the
phone's contract. It NEVER calls Localization.set_timezone: core's _scheduler routes do (they set one
global zone), the phone's zone is stored per key and passed to ScheduledTask.create instead.
"""

from __future__ import annotations

from usr.plugins.a0_pocket.helpers import phone_api

PREVIEW = 500
DROP = ("token", "system_prompt", "prompt", "last_result")   # token: an ad-hoc task's secret; texts: task_get only
SCHEDULE_FIELDS = ("minute", "hour", "day", "month", "weekday")


class TaskNotFound(phone_api.Refusal):
    def __init__(self):
        super().__init__(404, "task_not_found", "This task does not exist on the server.")


def _state(task) -> str:
    return getattr(task.state, "value", str(task.state))


def to_phone(task) -> dict:
    from helpers.task_scheduler import serialize_task

    d = serialize_task(task)
    full = d.get("last_result") or ""
    for k in DROP:
        d.pop(k, None)
    d["state"] = _state(task)
    d["last_result_preview"] = full[:PREVIEW]
    d["last_result_truncated"] = len(full) > PREVIEW
    d["read_only"] = bool(d.get("plugin_name"))               # a plugin's task refuses prompt edits
    return d


def full(task) -> dict:
    return {**to_phone(task), "prompt": task.prompt, "system_prompt": task.system_prompt,
            "last_result": task.last_result or ""}


def run_alive(s, task_uuid: str) -> bool | None:
    """Is a run of this task live in THIS Agent Zero? None when this Agent Zero does not show it.
    The scheduler registers a run before it sets RUNNING and unregisters it after its last state write
    (task_scheduler.py _run_task), so RUNNING with no registered run is a run that ended without its IDLE
    write: a chat reset cancels that write about half the time (J34a, measured on Agent Zero 2.16's defer.py)."""
    lock = getattr(s, "_running_tasks_lock", None)
    runs = getattr(s, "_running_deferred_tasks", None)
    if lock is None or not isinstance(runs, dict):
        return None
    with lock:
        return task_uuid in runs


async def scheduler():
    from helpers.task_scheduler import TaskScheduler, TaskState

    s = TaskScheduler.get()
    await s.reload()                                          # core's routes reload first
    for t in list(s.get_tasks()):                             # a RUNNING task with no live run: write the IDLE
        if t.state == TaskState.RUNNING and run_alive(s, t.uuid) is False:      # its cancel handler lost
            await s.update_task_checked(
                t.uuid, lambda x: x.state == TaskState.RUNNING and run_alive(s, x.uuid) is False,
                state=TaskState.IDLE)
    return s


async def load(task_id):
    s = await scheduler()
    task = s.get_task_by_uuid(str(task_id or "").strip()) if task_id else None
    if task is None:
        raise TaskNotFound()
    return s, task


def schedule_from(raw) -> "object":
    """A TaskSchedule from the phone's {minute, hour, day, month, weekday}, checked by building the
    CronTab Agent Zero itself builds (task_scheduler.py get_next_run), so a bad field is a 400 now and
    not an exception in every later tasks_list."""
    from crontab import CronTab
    from helpers.task_scheduler import TaskSchedule

    if not isinstance(raw, dict):
        raise phone_api.Refusal(400, "bad_schedule", "schedule must be an object with minute, hour, day, month, weekday.")
    parts = {}
    for k in SCHEDULE_FIELDS:
        v = str(raw.get(k, "*")).strip()
        if not v or len(v) > 64:
            raise phone_api.Refusal(400, "bad_schedule", f"schedule.{k} is empty or too long.")
        parts[k] = v
    schedule = TaskSchedule(**parts)
    try:
        CronTab(crontab=schedule.to_crontab())
    except Exception:
        raise phone_api.Refusal(400, "bad_schedule", "This schedule is not a valid cron schedule.")
    return schedule
