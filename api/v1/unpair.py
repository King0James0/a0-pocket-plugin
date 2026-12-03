from usr.plugins.a0_pocket.helpers import auth, phone_api


class Unpair(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/unpair — keyed: this phone forgets the server. It removes the
    CALLER only; a device ID in the body is ignored."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        device_id = self.device["id"]
        auth.remove_device(device_id)
        self.device = None
        return {"ok": True, "device_id": device_id}
