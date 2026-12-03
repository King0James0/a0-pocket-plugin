from usr.plugins.a0_pocket.helpers import chats, phone_api


class ChatStop(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/chat_stop {context_id} — keyed. Agent Zero's own stop
    (api/stop.py): kill the turn, unpause, log "Agent process stopped."."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        return chats.stop(chats.get_only(input.get("context_id")))
