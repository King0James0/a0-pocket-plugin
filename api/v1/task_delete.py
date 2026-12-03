from usr.plugins.a0_pocket.helpers import chats, phone_api, tasks


class TaskDelete(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/task_delete {task_id} — keyed. The steps and order of core
    plugins/_scheduler/api/scheduler_task_delete.py, with a GET-ONLY chat lookup (core's use_context
    would make a chat for a missing ID)."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        from agent import AgentContext
        from helpers import persist_chat
        from helpers.task_scheduler import TaskState

        s, task = await tasks.load(input.get("task_id"))
        ctx = None
        if task.context_id:
            try:
                ctx = chats.get_only(task.context_id, listed_only=False)   # a task's own chat is not listed
            except chats.ChatNotFound:
                pass
        if task.state == TaskState.RUNNING:
            s.cancel_running_task(task.uuid, terminate_thread=False)   # True would drain the ONE shared run loop:
                                                                      # every other running task would stop too
            if ctx:
                ctx.reset()
            await s.update_task(task.uuid, state=TaskState.IDLE)
            await s.save()
        if ctx and ctx.id == task.uuid:                          # the task's own chat goes with it
            AgentContext.remove(ctx.id)
            persist_chat.remove_chat(ctx.id)
        await s.remove_task_by_uuid(task.uuid)
        return {"ok": True, "task_id": task.uuid}
