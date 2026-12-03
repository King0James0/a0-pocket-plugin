from usr.plugins.a0_pocket.helpers import chats, phone_api


class ChatSend(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/chat_send {context_id?, text, attachments?} — keyed. No
    context_id makes a new chat. On a running chat this INTERVENES, like Agent Zero's own /message.
    The reply comes over the socket."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        return await chats.send(self, input, intervene=False)
