from usr.plugins.a0_pocket.helpers import chats, phone_api


class ChatHistory(phone_api.PhoneHandler):
    """GET /api/plugins/a0_pocket/v1/chat_history ?context_id&before_no&limit — keyed. The chat's
    messages (top agent's user and response items) and the cursor for the live socket."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["GET"]

    async def process(self, input: dict, request) -> dict:
        ctx = chats.get_only(input.get("context_id"))
        limit = chats.int_arg(input.get("limit"), 50, 1, 200, "limit")
        raw = input.get("before_no")
        before = None if raw in (None, "") else chats.int_arg(raw, 0, 0, 10**9, "before_no")
        messages, version = chats.history(ctx, before, limit)
        s = chats.summary(ctx)
        return {"ok": True, "context_id": ctx.id, "messages": messages, "log_guid": s["log_guid"],
                "log_version": version, "running": s["running"], "paused": s["paused"]}
