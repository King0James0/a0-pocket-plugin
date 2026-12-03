from usr.plugins.a0_pocket.helpers import phone_api


class Health(phone_api.PhoneHandler):
    """GET /api/plugins/a0_pocket/v1/health — no key needed."""

    discovery = True
    requires_key = False

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["GET"]

    async def process(self, input: dict, request) -> dict:
        return phone_api.health_body()
