from usr.plugins.a0_pocket.helpers import auth, phone_api


class Pair(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/pair — no key: trade a one-time code for a key."""

    requires_key = False
    max_body = 4 * 1024

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request):
        try:
            made = auth.pair(input.get("code", ""), input.get("device_name", ""),
                             input.get("app_version", ""),
                             request.headers.get(phone_api.contract.HEADER, ""))
        except auth.AuthError as e:
            extra = dict(e.extra)
            response = phone_api.error_response(e.status, e.code, e.message, **extra)
            if e.status == 429:
                response.headers["Retry-After"] = str(e.extra.get("retry_after", 60))
            return response
        return {"ok": True, **made,
                "server": {"plugin": phone_api.plugin_version(),
                           "contract": phone_api.contract.CONTRACT_VERSION}}
