from usr.plugins.a0_pocket.helpers import chats, menu, phone_api


class ChatCompact(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/chat_compact {context_id, action: stats | compact} — keyed.
    Agent Zero's own compaction (built-in plugin _chat_compaction): `stats` for the confirm step, then
    `compact` starts it. Refused while the chat runs and below Agent Zero's minimum size."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        return await menu.compact(chats.get_only(input.get("context_id")), str(input.get("action") or ""))
