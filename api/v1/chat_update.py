from usr.plugins.a0_pocket.helpers import chats, menu, phone_api


class ChatUpdate(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/chat_update {context_id, ONE of name | pinned | archived |
    agent_profile | model_preset} — keyed. Each change runs through Agent Zero's own route for it
    (archive is A0 Pocket's own list). Answers chat_info's body after the change."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        ctx = chats.get_only(input.get("context_id"))
        await menu.update(ctx, input)
        return menu.info(ctx)
