from usr.plugins.a0_pocket.helpers import chats, folders, phone_api


class ChatCreate(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/chat_create — keyed: a new, empty user chat; (1.2) with
    `project`, started in that Agent Zero project."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        project = folders.check_project(input["project"]) if input.get("project") is not None else None
        ctx = chats.create(self.thread_lock, self.device["id"], project)
        return {"ok": True, "chat": chats.summary(ctx)}
