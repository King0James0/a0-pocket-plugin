"""The ONE base handler every phone route uses.

Agent Zero serves a plugin route with no protection once its four switches are off, and it checks
the HTTP method only on a route's first call. So this class does, on EVERY call: the method, the
plugin's own enabled state, the contract version, and one error shape with no traceback text.

Route files import this MODULE (`from usr.plugins.a0_pocket.helpers import phone_api`) and
subclass `phone_api.PhoneHandler`; they never import the class by name, because Agent Zero's
loader takes the ApiHandler subclass whose class NAME sorts last in the route file, and an imported
`PhoneHandler` would win over a route class named, say, `Health`.
"""

from __future__ import annotations

import json

from flask import Request, Response

from helpers.api import ApiHandler
from usr.plugins.a0_pocket.helpers import contract
from usr.plugins.a0_pocket.helpers.setup import PLUGIN_NAME

PLUGIN_LABEL = "a0 pocket plugin"


def plugin_version() -> str:
    try:
        from helpers import plugins

        meta = plugins.get_plugin_meta(PLUGIN_NAME)
        return str(meta.version) if meta and meta.version else "unknown"
    except Exception:
        return "unknown"


def plugin_enabled() -> bool:
    from helpers import plugins

    return plugins.get_toggle_state(PLUGIN_NAME) == "enabled"


def json_response(body: dict, status: int = 200) -> Response:
    return Response(response=json.dumps(body), status=status, mimetype="application/json")


def error_response(status: int, code: str, message: str, **extra) -> Response:
    return json_response({"ok": False, "error": {"code": code, "message": message, **extra}}, status)


def _log_error(text: str) -> None:
    try:
        from helpers.print_style import PrintStyle

        PrintStyle.error(f"[{PLUGIN_NAME}] {text}")
    except Exception:
        print(f"[{PLUGIN_NAME}] {text}")


class PhoneHandler(ApiHandler):
    """Base class of every route the phone calls."""

    discovery = False

    @classmethod
    def requires_auth(cls) -> bool:
        return False

    @classmethod
    def requires_csrf(cls) -> bool:
        return False

    @classmethod
    def requires_api_key(cls) -> bool:
        return False

    @classmethod
    def requires_loopback(cls) -> bool:
        return False

    async def handle_request(self, request: Request) -> Response:
        try:
            methods = self.get_methods()
            if request.method not in methods:
                return error_response(
                    405,
                    "method_not_allowed",
                    f"{request.method} is not allowed here. Use {' or '.join(methods)}.",
                )
            if not plugin_enabled():
                return error_response(
                    503,
                    "plugin_disabled",
                    "The A0 Pocket plugin is turned off in Agent Zero. Turn it on in Agent Zero's "
                    "Plugins list.",
                )
            problem = contract.check(
                request.headers.get(contract.HEADER), plugin_version(), self.discovery
            )
            if problem:
                status = problem.pop("status")
                code = problem.pop("code")
                message = problem.pop("message")
                return error_response(status, code, message, **problem)

            if request.is_json and request.data:
                body = request.get_json(silent=True)
                input_data = body if isinstance(body, dict) else {}
            else:
                input_data = request.args.to_dict()

            output = await self.process(input_data, request)
            if isinstance(output, Response):
                return output
            return json_response(output)
        except Exception as e:
            _log_error(f"{type(self).__name__} failed: {type(e).__name__}: {e}")
            return error_response(
                500,
                "server_error",
                "The server could not finish this call. Agent Zero's log has the details.",
            )


def health_body() -> dict:
    """What anybody may read: no key is needed, so it names only the plugin, its version and the
    contract version."""
    return {
        "ok": True,
        "name": PLUGIN_LABEL,
        "version": plugin_version(),
        "contract": contract.CONTRACT_VERSION,
    }
