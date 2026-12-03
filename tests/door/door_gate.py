"""door_gate — the plugin tested at its DOOR, in a THROWAWAY Agent Zero container.

ONE command: it starts a throwaway container of the named image (its own empty volume, bound to
127.0.0.1, a random login), installs the plugin ZIP through Agent Zero's own Plugin Installer,
calls the routes the way a phone does, checks install, disable, uninstall and reinstall, prints one
PASS or FAIL line per check, and removes the container (also on an error).

Run it on a machine with Docker, the plugin zip and Python 3.10+ (standard library only):

  python3 tests/door/door_gate.py --zip dist/a0_pocket-v0.1.0.zip \\
      [--image agent0ai/agent-zero:latest] [--port 50090] [--memory 4g] [--keep]

Exit 0 = every check PASS. Never point it at an Agent Zero you use: it makes its own.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import io
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile

PLUGIN = "a0_pocket"
PREFIX = f"/api/plugins/{PLUGIN}/v1"
HEADER = "X-A0Pocket-Contract"
DATA_DIR = f"/a0/usr/{PLUGIN}"
PLUGIN_DIR = f"/a0/usr/plugins/{PLUGIN}"

RESULTS: list[tuple[str, bool, str]] = []
BODIES: list[bytes] = []


def record(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" — {detail}" if detail else ""), flush=True)
    return ok


def docker(*args: str, timeout: int = 120, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout,
                          check=check)


def in_container(name: str, *cmd: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    args = ["exec"] + (["-i"] if stdin is not None else []) + [name, *cmd]
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=120,
                          input=stdin)


def path_exists(name: str, path: str) -> bool:
    return in_container(name, "test", "-e", path).returncode == 0


class Http:
    """A caller. `web=True` keeps cookies (the logged-in web page); a phone sends none."""

    def __init__(self, base: str, web: bool = False):
        self.base = base
        handlers = [urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())] if web else []
        self.opener = urllib.request.build_opener(*handlers)
        self.csrf = ""

    def call(self, method: str, path: str, body: bytes | None = None,
             headers: dict | None = None) -> tuple[int, bytes]:
        req = urllib.request.Request(self.base + path, data=body, method=method,
                                     headers=headers or {})
        try:
            with self.opener.open(req, timeout=60) as r:
                data = r.read()
                status = r.status
        except urllib.error.HTTPError as e:
            data = e.read()
            status = e.code
        BODIES.append(data)
        return status, data

    def login(self, user: str, password: str) -> None:
        form = urllib.parse.urlencode({"username": user, "password": password}).encode()
        self.call("POST", "/login", form, {"Content-Type": "application/x-www-form-urlencoded"})
        status, data = self.call("GET", "/api/csrf_token")
        self.csrf = json.loads(data).get("token", "") if status == 200 else ""

    def api(self, path: str, payload: dict) -> tuple[int, dict | str]:
        status, data = self.call("POST", path, json.dumps(payload).encode(),
                                 {"Content-Type": "application/json", "X-CSRF-Token": self.csrf})
        try:
            return status, json.loads(data)
        except ValueError:
            return status, data.decode("utf-8", "replace")

    def install_zip(self, zip_bytes: bytes, filename: str) -> tuple[int, dict | str]:
        boundary = uuid.uuid4().hex
        parts = [
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"action\"\r\n\r\ninstall_zip\r\n",
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"plugin_file\"; "
            f"filename=\"{filename}\"\r\nContent-Type: application/zip\r\n\r\n",
        ]
        body = parts[0].encode() + parts[1].encode() + zip_bytes + f"\r\n--{boundary}--\r\n".encode()
        status, data = self.call(
            "POST", "/api/plugins/_plugin_installer/plugin_install", body,
            {"Content-Type": f"multipart/form-data; boundary={boundary}", "X-CSRF-Token": self.csrf})
        try:
            return status, json.loads(data)
        except ValueError:
            return status, data.decode("utf-8", "replace")


def phone(base: str, method: str, route: str, contract: str | None = "1.0",
          body: dict | None = None) -> tuple[int, dict | str]:
    headers = {HEADER: contract} if contract else {}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    status, raw = Http(base).call(method, PREFIX + route, data, headers)
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw.decode("utf-8", "replace")


def err_code(body) -> str:
    return body.get("error", {}).get("code", "") if isinstance(body, dict) else ""


def broken_zip(good: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(good)) as src, zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == f"{PLUGIN}/plugin.yaml":
                data = b"name: [this is not valid yaml\n"
            dst.writestr(item, data)
    return out.getvalue()


WS_PROBE = r"""
import socketio, sys
def attempt(origin):
    c = socketio.Client(reconnection=False)
    try:
        c.connect("http://127.0.0.1:80", namespaces=["/ws"], headers={"Origin": origin},
                  transports=["polling"], wait_timeout=10)
        c.disconnect()
        return "connected"
    except Exception as e:
        return "refused:" + type(e).__name__
print(attempt("http://127.0.0.1:80"))
print(attempt("http://wrong.example:80"))
"""


def wait_ready(base: str, seconds: int = 300) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            status, _ = Http(base).call("GET", "/")
            if status in (200, 302):
                return True
        except Exception:
            pass
        time.sleep(3)
    return False


def tracebacks(name: str) -> int:
    logs = docker("logs", name, timeout=60)
    return (logs.stdout + logs.stderr).count("Traceback")


def run_checks(base: str, name: str, user: str, password: str, zip_bytes: bytes,
               zip_name: str, version: str) -> None:
    web = Http(base, web=True)
    web.login(user, password)
    record("login and CSRF token", bool(web.csrf))

    # P1: a broken plugin.yaml must not install.
    status, body = web.install_zip(broken_zip(zip_bytes), zip_name)
    ok = isinstance(body, dict) and body.get("success") is False and not path_exists(name, PLUGIN_DIR)
    record("install: a zip with a broken plugin.yaml is refused", ok, str(body)[:160])

    # P1: the real zip installs through the Plugin Installer.
    status, body = web.install_zip(zip_bytes, zip_name)
    record("install: the zip installs through the Plugin Installer",
           isinstance(body, dict) and body.get("success") is True and body.get("plugin_name") == PLUGIN,
           str(body)[:160])
    record("install: the plugin folder and the data folder exist",
           path_exists(name, f"{PLUGIN_DIR}/plugin.yaml") and path_exists(name, DATA_DIR))
    status, body = web.api("/api/plugins", {"action": "get_toggle_status", "plugin_name": PLUGIN})
    record("install: the plugin is listed as enabled",
           isinstance(body, dict) and body.get("status") == "enabled", str(body)[:160])

    # Agent Zero's own answer to the FIRST call of a route with a wrong method: text, no traceback.
    status, body = phone(base, "DELETE", "/health")
    record("method: the FIRST DELETE (cold route) is Agent Zero's 405, with no traceback",
           status == 405 and "Traceback" not in str(body), f"{status} {str(body)[:80]}")

    # P5: health and the version handshake, as a phone calls them (no cookie, no key).
    status, body = phone(base, "GET", "/health", contract=None)
    want = {"ok": True, "name": "a0 pocket plugin", "version": version, "contract": "1.0"}
    record("health: no header answers name, version and contract only",
           status == 200 and body == want, f"{status} {body}")
    for v in ("1.0", "1.9"):
        status, body = phone(base, "GET", "/health", contract=v)
        record(f"health: CONTROL same MAJOR {v} works", status == 200 and body == want, f"{status}")
    for v, side in (("0.9", "app"), ("2.0", "plugin")):
        status, body = phone(base, "GET", "/health", contract=v)
        msg = body.get("error", {}).get("message", "") if isinstance(body, dict) else ""
        ok = (status == 409 and err_code(body) == "contract_mismatch" and v in msg
              and "1.0" in msg and version in msg and f"Update the A0 Pocket {side}" in msg)
        record(f"health: MAJOR {v} gets the sentence (update the {side})", ok, f"{status} {msg}")
    status, body = phone(base, "GET", "/health", contract="abc")
    record("health: a malformed header is a 400 contract_invalid",
           status == 400 and err_code(body) == "contract_invalid", f"{status} {body}")

    # P3/F5: the method is checked on EVERY call, not only the first.
    phone(base, "GET", "/health")
    results = [phone(base, "DELETE", "/health") for _ in range(2)]
    ok = all(s == 405 and err_code(b) == "method_not_allowed" for s, b in results)
    record("method: DELETE after a GET answers the plugin's 405, twice", ok, str(results)[:160])

    # P3: a disabled plugin's routes answer 503 with one sentence; CONTROL on again -> 200.
    web.api("/api/plugins", {"action": "toggle_plugin", "plugin_name": PLUGIN, "enabled": False})
    status, body = phone(base, "GET", "/health")
    record("disabled: health answers 503 plugin_disabled",
           status == 503 and err_code(body) == "plugin_disabled", f"{status} {body}")
    web.api("/api/plugins", {"action": "toggle_plugin", "plugin_name": PLUGIN, "enabled": True})
    status, body = phone(base, "GET", "/health")
    record("disabled: CONTROL enabled again answers 200", status == 200, f"{status}")

    # Pre-flight probe 14: a WebSocket with a wrong Origin is refused; CONTROL the right one connects.
    probe = in_container(name, "/opt/venv-a0/bin/python", "-", stdin=WS_PROBE)
    lines = probe.stdout.strip().splitlines()
    if len(lines) == 2:
        record("ws: CONTROL the matching Origin connects", lines[0] == "connected", lines[0])
        record("ws: a wrong Origin is refused", lines[1].startswith("refused"), lines[1])
    else:
        record("ws: the Origin probe ran", False, (probe.stdout + probe.stderr)[-200:])

    # P1 + house rule 20: uninstall keeps the user's data by default; reinstall keeps working.
    marker = f"{DATA_DIR}/door-gate-marker.txt"
    in_container(name, "sh", "-c", f"echo kept > {marker}")
    status, body = web.api("/api/plugins", {"action": "delete_plugin", "plugin_name": PLUGIN})
    record("uninstall: the Plugins API removes the plugin", status == 200 and isinstance(body, dict)
           and body.get("ok") is True, f"{status} {body}")
    record("uninstall: the plugin folder is gone", not path_exists(name, PLUGIN_DIR))
    record("uninstall: the data folder STAYS (setting off)", path_exists(name, marker))
    status, body = phone(base, "GET", "/health")
    record("uninstall: the route is gone (404)", status == 404, f"{status}")

    status, body = web.install_zip(zip_bytes, zip_name)
    status_h, body_h = phone(base, "GET", "/health")
    record("reinstall: installs again and health answers 200",
           isinstance(body, dict) and body.get("success") is True and status_h == 200,
           f"{str(body)[:100]} health {status_h}")
    record("reinstall: the kept data is still there", path_exists(name, marker))

    status, body = web.api("/api/plugins", {
        "action": "save_config", "plugin_name": PLUGIN, "project_name": "", "agent_profile": "",
        "settings": {"delete_data_on_uninstall": True}})
    record("delete-data: the setting saves", status == 200, f"{status} {body}")
    status, body = web.api("/api/plugins", {"action": "delete_plugin", "plugin_name": PLUGIN})
    record("delete-data: with the setting ON, uninstall leaves no data folder",
           status == 200 and not path_exists(name, DATA_DIR) and not path_exists(name, PLUGIN_DIR),
           f"{status} data_left={path_exists(name, DATA_DIR)}")

    leaked = [b for b in BODIES if b"Traceback" in b]
    record("no answer body holds traceback text", not leaked, f"{len(leaked)} bodies")
    n = tracebacks(name)
    record("the container log holds 0 tracebacks", n == 0, f"{n}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", required=True)
    ap.add_argument("--image", default="agent0ai/agent-zero:latest")
    ap.add_argument("--port", type=int, default=50090)
    ap.add_argument("--memory", default="4g")
    ap.add_argument("--keep", action="store_true", help="leave the container for a look")
    a = ap.parse_args()

    with open(a.zip, "rb") as f:
        zip_bytes = f.read()
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        inner = z.read(f"{PLUGIN}/plugin.yaml").decode()
    version = next(l.split(":", 1)[1].strip() for l in inner.splitlines() if l.startswith("version:"))

    name = f"a0pocket-door-{a.port}"
    user, password = "door" + secrets.token_hex(4), secrets.token_urlsafe(18)
    base = f"http://127.0.0.1:{a.port}"
    started = docker("run", "-d", "--name", name, f"--memory={a.memory}",
                     "-p", f"127.0.0.1:{a.port}:80",
                     "-e", f"AUTH_LOGIN={user}", "-e", f"AUTH_PASSWORD={password}", a.image,
                     timeout=300)
    if started.returncode != 0:
        print(f"FAIL start the throwaway container — {started.stderr.strip()[-200:]}")
        return 2
    try:
        describe = in_container(name, "sh", "-c", "git -C /a0 describe --tags 2>/dev/null || "
                                "git -C /git/agent-zero describe --tags 2>/dev/null")
        print(f"door_gate: image {a.image}, Agent Zero {describe.stdout.strip() or 'unknown'}, "
              f"plugin {version}, container {name}", flush=True)
        if not record("the throwaway Agent Zero answers", wait_ready(base)):
            return 1
        run_checks(base, name, user, password, zip_bytes, os.path.basename(a.zip), version)
    finally:
        if not a.keep:
            docker("rm", "-f", name, timeout=120)
            gone = docker("ps", "-a", "-q", "--filter", f"name=^{name}$").stdout.strip() == ""
            print(f"door_gate: container removed: {'yes' if gone else 'NO'}")
    failed = [r for r in RESULTS if not r[1]]
    print(f"door_gate: {'PASS' if not failed else 'FAIL'} {len(RESULTS) - len(failed)}/{len(RESULTS)}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
