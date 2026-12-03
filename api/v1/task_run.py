from usr.plugins.a0_pocket.helpers import phone_api, tasks


class TaskRun(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/task_run {task_id} — keyed. Starts one run now. Agent Zero starts
    its own background run and returns (task_scheduler.py run_task_by_uuid), so it is awaited directly."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        from helpers.task_scheduler import TaskState

        s, task = await tasks.load(input.get("task_id"))
        if task.state == TaskState.RUNNING:
            raise phone_api.Refusal(409, "task_busy", "This task is running now.")
        if task.state == TaskState.DISABLED:
            raise phone_api.Refusal(409, "task_disabled", "This task is turned off. Turn it on first.")
        try:
            await s.run_task_by_uuid(task.uuid)
        except ValueError as e:                                  # it changed between the check and the run
            raise phone_api.Refusal(409, "task_busy", str(e)[:200])
        return {"ok": True, "task": tasks.to_phone(s.get_task_by_uuid(task.uuid) or task)}
