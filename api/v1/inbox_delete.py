from usr.plugins.a0_pocket.helpers import inbox, phone_api


class InboxDelete(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/inbox_delete {ids} | {all: true} — keyed. Deletes THIS phone's rows;
    another phone's ids delete nothing."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        me = self.device["id"]
        if input.get("all") is True:
            return {"ok": True, "deleted": inbox.delete(me, [], everything=True)}
        return {"ok": True, "deleted": inbox.delete(me, inbox.ids_from(input))}
