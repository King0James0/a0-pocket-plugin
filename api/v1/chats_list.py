from usr.plugins.a0_pocket.helpers import chats, menu, phone_api


class ChatsList(phone_api.PhoneHandler):
    """GET /api/plugins/a0_pocket/v1/chats_list — keyed: every user chat, newest first. Never creates.
    Each chat also says whether it is pinned (Agent Zero's pin list) and archived (A0 Pocket's own)."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["GET"]

    async def process(self, input: dict, request) -> dict:
        pinned, archived = menu.pinned_ids(), menu.archived_ids()
        return {"ok": True, "chats": [{**chats.summary(c), "pinned": c.id in pinned, "archived": c.id in archived}
                                      for c in chats.listed_sorted()]}
