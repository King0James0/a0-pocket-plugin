from usr.plugins.a0_pocket.helpers import chats, menu, phone_api


class ChatInfo(phone_api.PhoneHandler):
    """GET /api/plugins/a0_pocket/v1/chat_info ?context_id — keyed. The open chat's menu and gauge:
    pinned, archived, tokens used and the context window (read from Agent Zero at each call), the agent
    profile and the model preset with their choices, and what is unavailable and why (helpers/menu.py)."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["GET"]

    async def process(self, input: dict, request) -> dict:
        return menu.info(chats.get_only(input.get("context_id")))
