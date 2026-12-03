from usr.plugins.a0_pocket.helpers import phone_api, tasks


class TaskDisable(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/task_disable {task_id} — keyed: the task is turned off (state
    disabled). A run in progress goes on to its end; the scheduler starts no new one."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        from helpers.task_scheduler import TaskState

        s, task = await tasks.load(input.get("task_id"))
        task = await s.update_task(task.uuid, state=TaskState.DISABLED) or task
        return {"ok": True, "task": tasks.to_phone(task)}
