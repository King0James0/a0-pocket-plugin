from usr.plugins.a0_pocket.helpers import chats, phone_api


class ChatCreate(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/chat_create — keyed: a new, empty user chat."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        ctx = chats.create(self.thread_lock, self.device["id"])
        return {"ok": True, "chat": chats.summary(ctx)}
