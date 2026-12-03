from usr.plugins.a0_pocket.helpers import auth, phone_api


class ClientInfo(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/client_info {tz} — keyed: this phone's time zone (an IANA name such
    as "Europe/Prague"), stored per key and used for the tasks this phone creates."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        import pytz

        tz = str(input.get("tz") or "").strip()
        try:
            if not tz or len(tz) > 64:
                raise ValueError
            pytz.timezone(tz)                                    # as core's normalize_schedule_timezone
        except Exception:
            raise phone_api.Refusal(400, "bad_timezone", "Send a time zone name such as Europe/Prague.")
        auth.set_device_tz(self.device["id"], tz)
        return {"ok": True, "tz": tz}
