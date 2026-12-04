from usr.plugins.a0_pocket.helpers import inbox, phone_api, tasks


class InboxUnreadCount(phone_api.PhoneHandler):
    """GET /api/plugins/a0_pocket/v1/inbox_unread_count — keyed: how many of THIS phone's rows are unread."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["GET"]

    async def process(self, input: dict, request) -> dict:
        inbox.resolve_runs(await tasks.scheduler())
        inbox.sync_alerts()
        return {"ok": True, "unread": inbox.unread(self.device["id"])}
