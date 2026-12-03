from usr.plugins.a0_pocket.helpers import inbox, phone_api, tasks


class TasksList(phone_api.PhoneHandler):
    """GET /api/plugins/a0_pocket/v1/tasks_list — keyed: every task of Agent Zero's scheduler. Reading
    the tasks also closes runs that ended with no result (plan P4)."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["GET"]

    async def process(self, input: dict, request) -> dict:
        s = await tasks.scheduler()
        inbox.resolve_runs(s)
        return {"ok": True, "tasks": [tasks.to_phone(t) for t in s.get_tasks()]}
