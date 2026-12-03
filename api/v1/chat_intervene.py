from usr.plugins.a0_pocket.helpers import chats, phone_api


class ChatIntervene(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/chat_intervene {context_id, text, attachments?} — keyed. The
    same send as chat_send, but the chat must exist (no new chat)."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        return await chats.send(self, input, intervene=True)
