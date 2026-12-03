from usr.plugins.a0_pocket.helpers import phone_api, tasks


class TaskEnable(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/task_enable {task_id} — keyed: a turned-off task is turned on
    (state idle). A running task is left alone (409): idle would hide a run in progress."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        from helpers.task_scheduler import TaskState

        s, task = await tasks.load(input.get("task_id"))
        if task.state == TaskState.RUNNING:
            raise phone_api.Refusal(409, "task_busy", "This task is running now.")
        task = await s.update_task(task.uuid, state=TaskState.IDLE) or task
        return {"ok": True, "task": tasks.to_phone(task)}
