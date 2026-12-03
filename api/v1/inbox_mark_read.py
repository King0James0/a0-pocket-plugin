from usr.plugins.a0_pocket.helpers import inbox, phone_api


class InboxMarkRead(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/inbox_mark_read {ids} | {all: true} | {context_id} — keyed. Marks
    THIS phone's rows read; another phone's ids change nothing."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        me = self.device["id"]
        if input.get("all") is True:
            return {"ok": True, "changed": inbox.mark_read(me, [], everything=True)}
        cid = input.get("context_id")
        if isinstance(cid, str) and cid.strip():
            return {"ok": True, "changed": inbox.mark_read(me, [], context_id=cid.strip())}
        return {"ok": True, "changed": inbox.mark_read(me, inbox.ids_from(input))}
