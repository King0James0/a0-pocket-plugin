from usr.plugins.a0_pocket.helpers import chats, inbox, phone_api, tasks


class InboxList(phone_api.PhoneHandler):
    """GET /api/plugins/a0_pocket/v1/inbox_list ?before_id&limit — keyed: THIS phone's what-is-new rows,
    newest first. Reading closes runs that ended with no result first (plan P4)."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["GET"]

    async def process(self, input: dict, request) -> dict:
        limit = chats.int_arg(input.get("limit"), 50, 1, 100, "limit")
        raw = input.get("before_id")
        before = None if raw in (None, "") else chats.int_arg(raw, 0, 0, 2 ** 62, "before_id")
        inbox.resolve_runs(await tasks.scheduler())
        inbox.sync_alerts()
        me = self.device["id"]
        return {"ok": True, "items": inbox.page(me, before, limit), "unread": inbox.unread(me)}
