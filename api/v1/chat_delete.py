import shutil

from usr.plugins.a0_pocket.helpers import chats, menu, phone_api


class ChatDelete(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/chat_delete {context_id} — keyed. The steps and order of core
    api/chat_remove.py, with a get-only lookup (an unknown ID answers 404 here), and this plugin's
    attachment folder removed too."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        from agent import AgentContext
        from helpers import persist_chat
        from helpers.state_monitor_integration import mark_dirty_all
        from helpers.task_scheduler import TaskScheduler

        ctx = chats.get_only(input.get("context_id"))
        cid = ctx.id
        scheduler = TaskScheduler.get()
        scheduler.cancel_tasks_by_context(cid, terminate_thread=True)
        ctx.reset()
        AgentContext.remove(cid)
        persist_chat.remove_chat(cid)
        await scheduler.reload()
        for task in scheduler.get_tasks_by_context_id(cid):
            await scheduler.remove_task_by_uuid(task.uuid)
        shutil.rmtree(chats.attach_dir(cid), ignore_errors=True)
        menu.set_archived(cid, False)                                  # its archive mark goes with it
        mark_dirty_all(reason="a0_pocket.chat_delete")
        return {"ok": True, "context_id": cid}
