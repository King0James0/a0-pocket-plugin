from usr.plugins.a0_pocket.helpers import chats, phone_api


class ChatsList(phone_api.PhoneHandler):
    """GET /api/plugins/a0_pocket/v1/chats_list — keyed: every user chat, newest first. Never creates."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["GET"]

    async def process(self, input: dict, request) -> dict:
        return {"ok": True, "chats": [chats.summary(c) for c in chats.listed_sorted()]}
