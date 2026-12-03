"""POST /api/plugins/a0_pocket/admin/pairing — the pairing PAGE's handler, not a phone route.

Agent Zero's own login and CSRF checks stay ON (the ApiHandler defaults). This file never imports
`phone_api`: Agent Zero's loader takes the ApiHandler subclass whose name sorts last, and a phone
handler class must never be the one it picks here.
"""

from helpers.api import ApiHandler, Request, Response

from usr.plugins.a0_pocket.helpers import auth, live
from usr.plugins.a0_pocket.helpers.setup import PLUGIN_NAME

OFF = ("The A0 Pocket plugin is turned off in Agent Zero. Turn it on in the Plugins list to pair "
       "or remove phones.")


def _login_set() -> bool:
    from helpers import login

    return bool(login.get_credentials_hash())


def _enabled() -> bool:
    from helpers import plugins

    return plugins.get_toggle_state(PLUGIN_NAME) == "enabled"


class Pairing(ApiHandler):
    async def process(self, input: dict, request: Request) -> dict | Response:
        try:
            if not _enabled():
                return {"ok": False, "error": OFF}
            action = input.get("action", "status")
            if action == "status":
                return {"ok": True, "login_set": _login_set(), "phones": len(auth.list_devices()),
                        "sockets": sum(live.counts().values())}
            if action == "make_code":
                code, expires_at = auth.make_code()
                return {"ok": True, "code": code, "expires_at": expires_at,
                        "ttl_s": auth.CODE_TTL_S}
            if action == "list":
                online = live.counts()
                return {"ok": True, "phones": [{**p, "sockets": online.get(p["id"], 0)}
                                               for p in auth.list_devices()]}
            if action == "remove":
                if not auth.remove_device(str(input.get("device_id", ""))):
                    return {"ok": False, "error": "No paired phone has this ID."}
                return {"ok": True}
            if action == "remove_all":
                if input.get("confirm") is not True:
                    return {"ok": False, "error": "Removing all phones needs a confirm."}
                return {"ok": True, "removed": auth.remove_all()}
            return {"ok": False, "error": "This action is not known."}
        except Exception as e:
            from helpers.print_style import PrintStyle

            PrintStyle.error(f"[{PLUGIN_NAME}] pairing page action failed: {type(e).__name__}: {e}")
            return {"ok": False, "error": "The action failed. Agent Zero's log has the details."}
