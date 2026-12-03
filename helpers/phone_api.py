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
from usr.plugins.a0_pocket.helpers import auth, contract
from usr.plugins.a0_pocket.helpers.setup import PLUGIN_NAME

PLUGIN_LABEL = "a0 pocket plugin"
MAX_BODY = 64 * 1024
WINDOW_HINT = 60


def plugin_version() -> str:
    try:
        from helpers import plugins

        meta = plugins.get_plugin_meta(PLUGIN_NAME)
        return str(meta.version) if meta and meta.version else "unknown"
    except Exception:
        return "unknown"


def agent_zero_version() -> str:
    try:
        from helpers import git

        return str(git.get_version()).strip() or "unknown"
    except Exception:
        return "unknown"


def plugin_enabled() -> bool:
    from helpers import plugins

    return plugins.get_toggle_state(PLUGIN_NAME) == "enabled"


def json_response(body: dict, status: int = 200) -> Response:
    return Response(response=json.dumps(body), status=status, mimetype="application/json")


def error_response(status: int, code: str, message: str, **extra) -> Response:
    return json_response({"ok": False, "error": {"code": code, "message": message, **extra}}, status)


class Refusal(Exception):
    """Raised by a route or a helper; the base handler answers it with error_response."""

    def __init__(self, status: int, code: str, message: str, **extra):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra


def _log_error(text: str) -> None:
    try:
        from helpers.print_style import PrintStyle

        PrintStyle.error(f"[{PLUGIN_NAME}] {text}")
    except Exception:
        print(f"[{PLUGIN_NAME}] {text}")


def _log_call(device_id: str, route: str, status: int, code: str) -> None:
    """One line for every refused or failed call, naming the device (or the ID it claimed)."""
    _log_error(f"device={device_id or '-'} route={route} status={status} code={code}")


class PhoneHandler(ApiHandler):
    """Base class of every route the phone calls."""

    discovery = False
    requires_key = True
    max_body = MAX_BODY
    streams_body = False      # True: the route reads request.stream itself, with its own cap
    device: dict | None = None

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
        self.device = None
        route = type(self).__name__
        try:
            response = await self._answer(request)
        except Exception as e:
            _log_error(f"{route} failed: {type(e).__name__}: {e}")
            response = error_response(
                500,
                "server_error",
                "The server could not finish this call. Agent Zero's log has the details.",
            )
        failed = response.status_code >= 400
        device_id = self.device["id"] if self.device else ""
        if failed:
            try:
                error = json.loads(response.get_data()).get("error", {})
            except Exception:
                error = {}
            _log_call(device_id or error.get("device_id", ""), route, response.status_code,
                      error.get("code", ""))
        if device_id:
            try:
                auth.count_call(device_id, failed)
            except Exception as e:
                _log_error(f"could not count a call for device={device_id}: {type(e).__name__}")
        return response

    async def _answer(self, request: Request) -> Response:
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
        # Read at most max_body + 1 bytes ourselves: a chunked body has no Content-Length, and
        # Flask's own `request.data` would read up to its own (very large) limit.
        raw = b"" if request.method == "GET" or self.streams_body else request.stream.read(self.max_body + 1)
        if (request.content_length or 0) > self.max_body or len(raw) > self.max_body:
            return error_response(
                413, "body_too_large",
                f"This call sends more than {self.max_body} bytes, the most this route takes.")
        header = request.headers.get(contract.HEADER)
        if self.requires_key:
            try:
                self.device = auth.verify(request.headers.get(auth.KEY_HEADER), header)
            except auth.AuthError as e:
                extra = dict(e.extra)
                if e.device_id:
                    extra["device_id"] = e.device_id
                response = error_response(e.status, e.code, e.message, **extra)
                if e.status == 429:
                    response.headers["Retry-After"] = str(e.extra.get("retry_after", WINDOW_HINT))
                return response
        problem = contract.check(header, plugin_version(), self.discovery)
        if problem:
            status = problem.pop("status")
            code = problem.pop("code")
            message = problem.pop("message")
            if self.device:
                problem["device_id"] = self.device["id"]
            return error_response(status, code, message, **problem)

        if raw and request.is_json:
            try:
                body = json.loads(raw)
            except ValueError:
                body = None
            input_data = body if isinstance(body, dict) else {}
        else:
            input_data = request.args.to_dict()

        try:
            output = await self.process(input_data, request)
        except Refusal as r:
            return error_response(r.status, r.code, r.message, **r.extra)
        if isinstance(output, Response):
            return output
        return json_response(output)


def health_body() -> dict:
    """What anybody may read: no key is needed, so it names only the plugin, its version and the
    contract version."""
    return {
        "ok": True,
        "name": PLUGIN_LABEL,
        "version": plugin_version(),
        "contract": contract.CONTRACT_VERSION,
    }
