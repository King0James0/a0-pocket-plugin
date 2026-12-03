from usr.plugins.a0_pocket.helpers import phone_api


class Session(phone_api.PhoneHandler):
    """GET /api/plugins/a0_pocket/v1/session — keyed: who this phone is, and the server's versions."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["GET"]

    async def process(self, input: dict, request) -> dict:
        return {"ok": True, "device_id": self.device["id"], "name": self.device["name"],
                "plugin": phone_api.plugin_version(),
                "contract": phone_api.contract.CONTRACT_VERSION,
                "agent_zero": phone_api.agent_zero_version()}
