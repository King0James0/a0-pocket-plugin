from usr.plugins.a0_pocket.helpers import chats, phone_api


class ChatPause(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/chat_pause {context_id, paused} — keyed. Core api/pause.py
    sets the same flag. A send unpauses."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        ctx = chats.get_only(input.get("context_id"))
        paused = input.get("paused")
        if not isinstance(paused, bool):
            raise chats.BadInput("bad_request", "paused must be true or false.")
        ctx.paused = paused
        return {"ok": True, "context_id": ctx.id, "paused": ctx.paused}
