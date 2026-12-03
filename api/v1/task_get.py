from usr.plugins.a0_pocket.helpers import phone_api, tasks


class TaskGet(phone_api.PhoneHandler):
    """GET /api/plugins/a0_pocket/v1/task_get ?task_id — keyed: one task with its prompts and its full
    last result."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["GET"]

    async def process(self, input: dict, request) -> dict:
        _, task = await tasks.load(input.get("task_id"))
        return {"ok": True, "task": tasks.full(task)}
