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
import hashlib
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

import stub_model   # tests/door/stub_model.py
from stub_model import stub_first_token_at, stub_set, stub_start, stub_turns

PLUGIN = "a0_pocket"
PREFIX = f"/api/plugins/{PLUGIN}/v1"
HEADER = "X-A0Pocket-Contract"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from helpers.contract import CONTRACT_VERSION as CONTRACT  # noqa: E402  the server's own version
KEY_HEADER = "X-A0Pocket-Key"
DATA_DIR = f"/a0/usr/{PLUGIN}"
DB = f"{DATA_DIR}/pocket.db"
PLUGIN_DIR = f"/a0/usr/plugins/{PLUGIN}"
PAGE = f"/api/plugins/{PLUGIN}/admin/pairing"
PY = "/opt/venv-a0/bin/python"   # set per container by pick_python()
PYTHONS = ("/opt/venv-a0/bin/python", "/usr/local/bin/python")   # Agent Zero 2.x, then v3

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


def key_scan(name: str, secret: str, folder: str = DATA_DIR) -> tuple[bool, str]:
    """Is [secret] in no file under [folder]? The answer names every file that holds it and every file grep could
    not read. A file that vanished during the scan (SQLite's journal, 0.2.0 rig: grep rc=2) is named but does not
    fail; any other read error fails, because that file could hold the secret."""
    scan = in_container(name, "grep", "-r", "-a", "-F", "-l", "-e", secret, folder)   # -e: a key may start with "-"
    holders = [line for line in scan.stdout.splitlines() if line.strip()]
    errors = [line for line in scan.stderr.splitlines() if line.strip()]
    unread = [line for line in errors if not line.endswith("No such file or directory")]
    clean = scan.returncode in (1, 2) and not holders and not unread
    return clean, f"grep rc={scan.returncode} holders={holders} unreadable={unread} vanished={len(errors) - len(unread)}"


def pick_python(name: str) -> bool:
    """Use the first Python in PYTHONS that can import Agent Zero's own web packages (aiohttp: the
    door's async socket client needs it): Agent Zero 2.x
    runs from /opt/venv-a0, v3 from the image's /usr/local/bin/python. A bare Python never passes."""
    global PY
    for path in PYTHONS:
        if in_container(name, path, "-c", "import flask, socketio, aiohttp").returncode == 0:
            PY = stub_model.PY = path
            return True
    return False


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
          body: dict | bytes | None = None, key: str | None = None,
          via: Http | None = None) -> tuple[int, dict | str]:
    headers = {HEADER: contract} if contract else {}
    if key:
        headers[KEY_HEADER] = key
    data = None
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    status, raw = (via or Http(base)).call(method, PREFIX + route, data, headers)
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw.decode("utf-8", "replace")


def raw_post(base: str, path: str, body, headers: dict, chunked: bool = False) -> tuple[int, str, bytes]:
    """One POST that does NOT follow a redirect (status, Location, body). With `chunked=True` the
    body is an iterable of bytes sent with Transfer-Encoding: chunked (no Content-Length)."""
    import http.client

    u = urllib.parse.urlparse(base)
    con = http.client.HTTPConnection(u.hostname, u.port, timeout=60)
    try:
        con.request("POST", path, body=body, headers=headers, encode_chunked=chunked)
        r = con.getresponse()
        data = r.read()
        BODIES.append(data)
        return r.status, r.getheader("Location", ""), data
    finally:
        con.close()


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


STUB_ERROR = "door stub error"     # stub_model's "error" mode: the failed-run check makes it on purpose


def tracebacks(name: str) -> int:
    """Tracebacks in the container log, minus the ones the failed-run check makes on purpose. A
    traceback is excused only when its frames pass through litellm AND the stub's error text is in
    the 3 non-blank lines after its frames, so a plain traceback is never hidden by a later stub line."""
    logs = docker("logs", name, timeout=60)
    count = 0
    for part in (logs.stdout + logs.stderr).split("Traceback (most recent call last):")[1:]:
        if not part.strip():
            continue                   # a "Traceback" line right before the next one: counted there
        lines = part.split("\n")[1:]
        i = 0
        while i < len(lines) and lines[i][:1] in (" ", "\t"):
            i += 1
        after = [line for line in lines[i:i + 8] if line.strip()][:3]
        if not ("/litellm/" in "\n".join(lines[:i]) and STUB_ERROR in "\n".join(after)):
            count += 1
    return count


def sql(name: str, statement: str, *params) -> str:
    """Run one statement on the plugin's data file inside the container (the test's clock and
    its look at what is stored). Prints the rows."""
    script = ("import sqlite3, sys, json\n"
              f"con = sqlite3.connect({DB!r}, isolation_level=None)\n"
              "rows = con.execute(sys.argv[1], json.loads(sys.argv[2])).fetchall()\n"
              "print(json.dumps(rows))\n")
    return in_container(name, PY, "-c", script, statement, json.dumps(list(params))).stdout.strip()


def make_code(web: Http) -> str:
    status, body = web.api(PAGE, {"action": "make_code"})
    return body.get("code", "") if isinstance(body, dict) else ""


def pair(base: str, code: str, device_name: str = "door phone") -> tuple[int, dict | str]:
    return phone(base, "POST", "/pair", body={"code": code, "device_name": device_name,
                                               "app_version": "0.0.1-door"})


def full_key(body) -> str:
    return f"{body['device_id']}.{body['key']}" if isinstance(body, dict) and body.get("key") else ""


def pairing_checks(base: str, name: str, web: Http, user: str, password: str) -> dict:
    """P3. Returns the keys that the lifecycle checks use later."""
    keys: dict[str, str] = {}

    # The page's handler keeps Agent Zero's login AND CSRF checks on.
    status, location, raw = raw_post(base, PAGE, json.dumps({"action": "status"}).encode(),
                                     {"Content-Type": "application/json"})
    record("page: with no login cookie the pairing handler answers Agent Zero's 302 to /login",
           status == 302 and "/login" in location, f"{status} {location} {raw[:60]!r}")
    status, raw = web.call("POST", PAGE, json.dumps({"action": "status"}).encode(),
                           {"Content-Type": "application/json"})
    record("page: logged in but with NO X-CSRF-Token the handler answers 403",
           status == 403 and b"CSRF" in raw, f"{status} {raw[:60]!r}")
    status, body = web.api(PAGE, {"action": "status"})
    record("page: CONTROL logged in, status answers and login_set is true",
           isinstance(body, dict) and body.get("ok") is True and body.get("login_set") is True,
           str(body)[:120])

    # Codes: wrong, used once, old, raced.
    status, body = pair(base, "ZZZZ-ZZZZ")
    record("pair: a wrong code is a 401 code_invalid",
           status == 401 and err_code(body) == "code_invalid", f"{status} {body}")
    code = make_code(web)
    status, body = pair(base, code, "phone A")
    ok = (status == 200 and str(body.get("device_id", "")).startswith("ph-")
          and len(body.get("device_id", "")) == 19 and len(body.get("key", "")) >= 40)
    record("pair: CONTROL a fresh code answers a device ID (ph- + 16 hex) and a key", ok,
           f"{status} {str(body.get('device_id') if isinstance(body, dict) else body)[:40]}")
    keys["A"] = full_key(body)
    status, body = pair(base, code, "phone A again")
    record("pair: the same code a second time is a 401 code_invalid",
           status == 401 and err_code(body) == "code_invalid", f"{status}")

    old = make_code(web)
    sql(name, "UPDATE pair_codes SET expires_at=1 WHERE used_at IS NULL")
    status, body = pair(base, old)
    record("pair: a code older than its 10 minutes is a 401 code_invalid",
           status == 401 and err_code(body) == "code_invalid", f"{status}")
    status, body = pair(base, make_code(web), "phone B")
    record("pair: CONTROL a new code after it works", status == 200, f"{status}")
    keys["B"] = full_key(body)

    import threading
    raced = make_code(web)
    answers: list[tuple[int, dict | str]] = []
    threads = [threading.Thread(target=lambda n=n: answers.append(pair(base, raced, f"race {n}")))
               for n in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wins = [b for s, b in answers if s == 200]
    record("pair: two phones racing with ONE code -> exactly one 200 and one 401",
           len(wins) == 1 and sorted(s for s, _ in answers) == [200, 401], str([s for s, _ in answers]))
    keys["C"] = full_key(wins[0]) if wins else ""

    # Wrong codes: 10 in a minute, then even a good code waits; after the minute it works.
    sql(name, "DELETE FROM attempts")
    tries = [pair(base, "ZZZZ-ZZZ" + str(n % 10)) for n in range(10)]
    good = make_code(web)
    status, body = pair(base, good, "phone D")
    retry = body.get("error", {}).get("retry_after") if isinstance(body, dict) else None
    record("pair: after 10 wrong codes in a minute the 11th call (a GOOD code) is a 429",
           all(s == 401 for s, _ in tries) and status == 429 and err_code(body) == "too_many_attempts"
           and isinstance(retry, int) and 0 < retry <= 61, f"{[s for s, _ in tries][-1]} {status} {retry}")
    sql(name, "UPDATE attempts SET at=at-61")
    status, body = pair(base, good, "phone D")
    record("pair: CONTROL after the minute the same good code works", status == 200, f"{status}")
    keys["D"] = full_key(body)

    # Keys.
    status, body = phone(base, "GET", "/session")
    record("key: no key is a 401 key_missing", status == 401 and err_code(body) == "key_missing",
           f"{status} {body}")
    a_id = keys["A"].split(".")[0]
    status, body = phone(base, "GET", "/session", key=a_id + ".not-the-key")
    record("key: a wrong key is a 401 key_invalid that names the device ID",
           status == 401 and err_code(body) == "key_invalid"
           and body.get("error", {}).get("device_id") == a_id, f"{status} {body}")
    status, body = phone(base, "GET", "/session", key=keys["A"])
    record("key: CONTROL the paired key answers its own device ID and the versions",
           status == 200 and isinstance(body, dict) and body.get("device_id") == a_id
           and body.get("name") == "phone A" and body.get("contract") == CONTRACT
           and str(body.get("agent_zero", "unknown")) not in ("", "unknown"), f"{status} {body}")
    status, body = phone(base, "GET", "/session", key="ph-000000.made-up")
    record("key: a made-up device ID is a 401 key_invalid", status == 401 and err_code(body) == "key_invalid",
           f"{status}")

    sql(name, "DELETE FROM attempts")
    tries = [phone(base, "GET", "/session", key=a_id + f".wrong{n}") for n in range(10)]
    status, body = phone(base, "GET", "/session", key=keys["A"])
    record("key: after 10 wrong keys for one ID, that ID's GOOD key is a 429",
           all(s == 401 for s, _ in tries) and status == 429 and err_code(body) == "too_many_attempts",
           f"{status} {body}")
    status, body = phone(base, "GET", "/session", key=keys["B"])
    record("key: CONTROL during that wait another phone's key works", status == 200, f"{status}")
    sql(name, "UPDATE attempts SET at=at-61")
    status, body = phone(base, "GET", "/session", key=keys["A"])
    record("key: CONTROL after the minute the good key works again", status == 200, f"{status}")

    status, body = phone(base, "GET", "/session", via=web)
    record("key: a logged-in web cookie with no key is still a 401 key_missing",
           status == 401 and err_code(body) == "key_missing", f"{status}")

    # The page removes one phone; the others stay.
    web.api(PAGE, {"action": "remove", "device_id": a_id})
    status, body = phone(base, "GET", "/session", key=keys["A"])
    record("remove: a key removed on the page is a 401 key_invalid",
           status == 401 and err_code(body) == "key_invalid", f"{status}")
    status, body = phone(base, "GET", "/session", key=keys["B"])
    record("remove: CONTROL another phone's key still works", status == 200, f"{status}")

    # unpair removes the CALLER only, whatever ID the body names.
    c_id = keys["C"].split(".")[0] if keys["C"] else ""
    status, body = phone(base, "POST", "/unpair", body={"device_id": c_id}, key=keys["B"])
    status_b, _ = phone(base, "GET", "/session", key=keys["B"])
    status_c, _ = phone(base, "GET", "/session", key=keys["C"])
    record("unpair: removes the calling phone only (another ID in the body is ignored)",
           status == 200 and status_b == 401 and status_c == 200, f"{status} B={status_b} C={status_c}")

    # Only the hash is stored.
    raw_key = keys["C"].split(".", 1)[1] if keys["C"] else "missing"
    clean, scanned = key_scan(name, raw_key)
    stored = sql(name, "SELECT count(*) FROM devices WHERE key_sha256=?",
                 hashlib.sha256(raw_key.encode()).hexdigest())
    record("store: the raw key is nowhere in the data folder; CONTROL its SHA-256 is",
           clean and stored == "[[1]]", f"{scanned} hash rows={stored}")

    # Two phones, one failing call each: the page and the log name each one.
    d_id = keys["D"].split(".")[0] if keys["D"] else ""
    before = {p["id"]: p["errors_24h"] for p in web.api(PAGE, {"action": "list"})[1].get("phones", [])}
    for k in (keys["C"], keys["D"]):
        phone(base, "GET", "/session", contract="2.0", key=k)
    after = {p["id"]: p["errors_24h"] for p in web.api(PAGE, {"action": "list"})[1].get("phones", [])}
    logs = docker("logs", name, timeout=60)
    text = logs.stdout + logs.stderr
    ok = all(after.get(i, 0) - before.get(i, 0) == 1 for i in (c_id, d_id)) and all(
        f"device={i} route=Session status=409" in text for i in (c_id, d_id))
    record("errors: two phones fail once each; the page and the log show each under its own ID",
           ok, f"before={before} after={after}")
    record("log: the raw key is not in Agent Zero's log; CONTROL its device ID is",
           raw_key not in text and c_id in text, f"key_in_log={raw_key in text} id_in_log={c_id in text}")
    status, body = phone(base, "GET", "/session", key="no-dot-here-" + raw_key[:20])
    logs = docker("logs", name, timeout=60)
    record("log: a key sent without its '<id>.' part is neither echoed nor logged",
           status == 401 and body.get("error", {}).get("device_id", "") == ""
           and raw_key[:20] not in logs.stdout + logs.stderr, f"{status} {body}")

    # A body over the limit.
    status, body = phone(base, "POST", "/pair", body=b'{"code": "' + b"x" * 5000 + b'"}')
    record("limit: a pairing body over 4 KB is a 413 body_too_large",
           status == 413 and err_code(body) == "body_too_large", f"{status}")
    status, body = phone(base, "POST", "/pair", body=b'{"code": "ZZZZ-ZZZZ", "device_name": ')
    record("input: a body that is not valid JSON is a 400 bad_request, not a 500",
           status == 400 and err_code(body) == "bad_request", f"{status} {body}")
    chunk_headers = {"Content-Type": "application/json", HEADER: "1.0"}
    small = [b'{"code": "ZZZZ-ZZZZ", ', b'"device_name": "chunked"}']
    s_small, _, r_small = raw_post(base, PREFIX + "/pair", iter(small), chunk_headers, chunked=True)
    big = [b'{"code": "'] + [b"x" * 7000] * 10 + [b'"}']
    s_big, _, r_big = raw_post(base, PREFIX + "/pair", iter(big), chunk_headers, chunked=True)
    try:
        big_code = err_code(json.loads(r_big))
    except ValueError:
        big_code = ""
    if s_small == 401:
        record("limit: a CHUNKED 70 KB pairing body is a 413 (CONTROL a small chunked body is read: 401)",
               s_big == 413 and big_code == "body_too_large", f"small={s_small} big={s_big} {big_code}")
    else:
        record("limit: the server passes no chunked body to the plugin (small=400 bad_request), so a "
               "chunked 70 KB body is never read either",
               s_small == 400 and s_big == 400, f"small={s_small} {r_small[:80]!r} big={s_big}")

    # A forced exception: the data folder replaced by a file.
    in_container(name, "sh", "-c", f"mv {DATA_DIR} {DATA_DIR}.aside && touch {DATA_DIR}")
    status, raw = Http(base).call("GET", PREFIX + "/session", None, {HEADER: "1.0", KEY_HEADER: keys["C"]})
    in_container(name, "sh", "-c", f"rm -f {DATA_DIR} && mv {DATA_DIR}.aside {DATA_DIR}")
    try:
        forced = json.loads(raw)
    except ValueError:
        forced = {}
    record("error: a forced exception answers 500 server_error in the contract shape, no traceback",
           status == 500 and err_code(forced) == "server_error" and b"Traceback" not in raw
           and b"File \"" not in raw, f"{status} {raw[:100]!r}")
    status, body = phone(base, "GET", "/session", key=keys["C"])
    record("error: CONTROL with the folder back the same key works", status == 200, f"{status}")

    # The page lists the phones and can remove them all (D stays for the lifecycle checks).
    status, body = web.api(PAGE, {"action": "list"})
    ids = sorted(p["id"] for p in body.get("phones", [])) if isinstance(body, dict) else []
    record("page: list shows exactly the phones still paired", ids == sorted([c_id, d_id]), str(ids))
    return keys


PAGE_CHECK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "page_check.py")


def run_page_check(name: str, user: str = "", password: str = "") -> dict:
    with open(PAGE_CHECK, encoding="utf-8") as f:
        script = f.read()
    probe = subprocess.run(["docker", "exec", "-i", name, PY, "-", user, password], input=script,
                           capture_output=True, text=True, timeout=240)
    try:
        return json.loads(probe.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"error": (probe.stdout + probe.stderr)[-300:]}


def ensure_browser(name: str) -> str:
    """A browser for the page check, in THIS throwaway container only. Agent Zero 2.x ships Playwright's
    Chrome; v3's image has none. Then Debian's own `chromium` is installed with the container's apt,
    the way Agent Zero v3's browser plugin installs it: apt checks the archive's signed Release file and
    each package's SHA256 and stops on a mismatch; Debian builds chromium for amd64 and arm64.
    Returns "" when a browser is there, else why not."""
    have = "ls /a0/tmp/playwright/chromium-*/chrome-linux64/chrome || command -v chromium"
    if in_container(name, "sh", "-c", have).returncode == 0:
        return ""
    r = docker("exec", name, "sh", "-c", "apt-get update -q && DEBIAN_FRONTEND=noninteractive "
               "apt-get install -y -q --no-install-recommends chromium fonts-liberation", timeout=900)
    ok = r.returncode == 0 and in_container(name, "sh", "-c", have).returncode == 0
    return "" if ok else ("apt: " + (r.stdout + r.stderr)[-240:])


def page_checks(name: str, user: str, password: str) -> None:
    """The pairing page in a real, freshly started browser (checked before any
    hand-over)."""
    missing = ensure_browser(name)
    record("page (browser): a browser is in the throwaway (Agent Zero's own, or Debian's chromium "
           "installed by apt in this container)", not missing, missing)
    r = run_page_check(name, user, password)
    if "error" in r:
        record("page (browser): the check ran", False, r["error"])
        return
    other, default = r["other_port"], r["default_port"]
    for label, p in (("a non-default port", other), ("the default port", default)):
        record(f"page (browser): opens from the Plugins path on {label}, no page error; "
               "CONTROL a planted error is caught",
               p.get("plugins_list_open") is True and p.get("page_open") is True and p.get("page_errors") == []
               and p.get("planted_error_caught") is True,
               f"list={p.get('plugins_list_open')} open={p.get('page_open')} errors={p.get('page_errors')} "
               f"planted={p.get('planted_error_caught')} (Agent Zero's own Plugins list, before: "
               f"{len(p.get('plugins_list_errors') or [])} error(s))")
    record("page (browser): the address field keeps a non-default port",
           other.get("field") == "http://127.0.0.1:18080", str(other.get("field")))
    record("page (browser): CONTROL on the default port the field has no port",
           default.get("field") == "http://127.0.0.1", str(default.get("field")))
    q_http, q_https = other.get("qr_for_http", {}), other.get("qr_for_https", {})
    record("page (browser): an http:// address shows the https sentence and NO QR",
           other.get("https_sentence_shown") is True and q_http.get("children") == 0
           and q_http.get("payload") is None and str(other.get("code", "")).count("-") == 1,
           f"sentence={other.get('https_sentence_shown')} qr={q_http} code={other.get('code')}")
    want = json.dumps({"a0pocket": 1, "url": "https://pocket.example:8443", "code": other.get("code")},
                      separators=(",", ":"))
    record("page (browser): CONTROL a typed https:// address draws the QR with exactly the field and the code",
           q_https.get("children", 0) > 0 and q_https.get("payload") == want
           and other.get("https_sentence_after_typing") is False, str(q_https)[:160])
    d = other.get("qr_drawn", {})
    total = d.get("total") or 0
    record("page (browser): CONTROL the QR is really drawn on the screen (a screenshot of its box has "
           "dark and light pixels, each 20-80 %)",
           total > 0 and all(0.2 <= d.get(k, 0) / total <= 0.8 for k in ("dark", "light")), str(d)[:160])
    print(f"door_gate: page browser = {r.get('browser', '?')}")
    record("page (browser): with a login set, the no-login warning is hidden",
           other.get("no_login_warning_shown") is False, str(other.get("no_login_warning_shown")))


def no_login_check(image: str, port: int, memory: str, zip_bytes: bytes, zip_name: str) -> None:
    """A second throwaway with NO login: the page's status says so (the page then shows the
    warning). Runs after the first container is removed (one container at a time)."""
    name = f"a0pocket-door-nologin-{port}"
    base = f"http://127.0.0.1:{port}"
    started = docker("run", "-d", "--name", name, f"--memory={memory}",
                     "-p", f"127.0.0.1:{port}:80", image, timeout=300)
    if started.returncode != 0:
        record("no-login: start the second throwaway", False, started.stderr.strip()[-160:])
        return
    try:
        if not record("no-login: the second throwaway answers", wait_ready(base)):
            return
        web = Http(base, web=True)
        status, data = web.call("GET", "/api/csrf_token", None, {"Origin": base})
        web.csrf = json.loads(data).get("token", "") if status == 200 else ""
        record("no-login: a CSRF token is given to a local Origin", bool(web.csrf), data[:120].decode("utf-8", "replace"))
        status, body = web.install_zip(zip_bytes, zip_name)
        installed = isinstance(body, dict) and body.get("success") is True
        status, body = web.api(PAGE, {"action": "status"})
        record("no-login: status says login_set is false (the page shows the warning)",
               installed and isinstance(body, dict) and body.get("ok") is True
               and body.get("login_set") is False, f"installed={installed} {str(body)[:100]}")
        ensure_browser(name)
        r = run_page_check(name)
        shown = r.get("other_port", {}).get("no_login_warning_shown") if "error" not in r else None
        record("no-login (browser): the page shows the no-login warning", shown is True,
               str(r.get("error", shown))[:160])
    finally:
        docker("rm", "-f", name, timeout=120)
        gone = docker("ps", "-a", "-q", "--filter", f"name=^{name}$").stdout.strip() == ""
        print(f"door_gate: second container removed: {'yes' if gone else 'NO'}")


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
    want = {"ok": True, "name": "a0 pocket plugin", "version": version, "contract": CONTRACT}
    record("health: no header answers name, version and contract only",
           status == 200 and body == want, f"{status} {body}")
    for v in ("1.0", "1.9"):          # 1.0 = the 0.1.x app: a newer MINOR plugin still answers it
        status, body = phone(base, "GET", "/health", contract=v)
        record(f"health: CONTROL same MAJOR {v} works", status == 200 and body == want, f"{status}")
    for v, side in (("0.9", "app"), ("2.0", "plugin")):
        status, body = phone(base, "GET", "/health", contract=v)
        msg = body.get("error", {}).get("message", "") if isinstance(body, dict) else ""
        ok = (status == 409 and err_code(body) == "contract_mismatch" and v in msg
              and CONTRACT in msg and version in msg and f"Update the A0 Pocket {side}" in msg)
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
    status, body = pair(base, "ZZZZ-ZZZZ")
    record("disabled: pair answers 503 plugin_disabled",
           status == 503 and err_code(body) == "plugin_disabled", f"{status}")
    status, body = web.api(PAGE, {"action": "make_code"})
    record("disabled: the pairing page's handler refuses with one sentence",
           isinstance(body, dict) and body.get("ok") is False and "turned off" in body.get("error", ""),
           str(body)[:120])
    web.api("/api/plugins", {"action": "toggle_plugin", "plugin_name": PLUGIN, "enabled": True})
    status, body = phone(base, "GET", "/health")
    record("disabled: CONTROL enabled again answers 200", status == 200, f"{status}")

    keys = pairing_checks(base, name, web, user, password)
    page_checks(name, user, password)
    # The 5th argument is THIS module: door_gate runs as __main__, and `import door_gate` in
    # chat_checks would load a second copy with its own empty RESULTS.
    from chat_checks import chat_checks
    chat_checks(base, name, web, keys, sys.modules[__name__])
    from stage4_checks import stage4_checks
    stage4_checks(base, name, web, keys, sys.modules[__name__])
    from bell_checks import bell_checks
    bell_checks(base, name, web, keys, sys.modules[__name__])
    from menu_checks import menu_checks
    menu_checks(base, name, web, keys, sys.modules[__name__])
    from project_checks import project_checks
    project_checks(base, name, web, keys, sys.modules[__name__])
    # Plan P6: one PASS/FAIL line per route of CONTRACT.md, each route checked alone.
    from route_lines import route_lines
    route_lines(base, name, web, sys.modules[__name__])

    # Pre-flight probe 14: a WebSocket with a wrong Origin is refused; CONTROL the right one connects.
    probe = in_container(name, PY, "-", stdin=WS_PROBE)
    lines = probe.stdout.strip().splitlines()
    if len(lines) == 2:
        record("ws: CONTROL the matching Origin connects", lines[0] == "connected", lines[0])
        record("ws: a wrong Origin is refused", lines[1].startswith("refused"), lines[1])
    else:
        record("ws: the Origin probe ran", False, (probe.stdout + probe.stderr)[-200:])

    # P1: uninstall keeps the user's data by default; reinstall keeps working.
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
    kept = sql(name, "SELECT COUNT(*) FROM inbox WHERE kind='alert'")
    record("reinstall: the alert rows are still there (the bell's own memory is not)", kept not in ("", "[[0]]"), kept)
    status, body = phone(base, "GET", "/session", key=keys["C"])
    record("reinstall: a phone paired before the uninstall still works with its key",
           status == 200, f"{status}")

    status, body = web.api("/api/plugins", {
        "action": "save_config", "plugin_name": PLUGIN, "project_name": "", "agent_profile": "",
        "settings": {"delete_data_on_uninstall": True}})
    record("delete-data: the setting saves", status == 200, f"{status} {body}")
    status, body = web.api("/api/plugins", {"action": "delete_plugin", "plugin_name": PLUGIN})
    record("delete-data: with the setting ON, uninstall leaves no data folder",
           status == 200 and not path_exists(name, DATA_DIR) and not path_exists(name, PLUGIN_DIR),
           f"{status} data_left={path_exists(name, DATA_DIR)}")
    web.install_zip(zip_bytes, zip_name)
    status, body = phone(base, "GET", "/session", key=keys["C"])
    record("delete-data: after a reinstall the old key is a 401 key_invalid",
           status == 401 and err_code(body) == "key_invalid", f"{status}")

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
        if not record("the door found Agent Zero's Python (it imports flask, socketio and aiohttp)",
                      pick_python(name), f"{PY} (tried {', '.join(PYTHONS)})"):
            return 1
        run_checks(base, name, user, password, zip_bytes, os.path.basename(a.zip), version)
    finally:
        if a.keep:
            print(f"door_gate: KEPT {name} on 127.0.0.1:{a.port}, its throwaway login: {user} {password}"
                  f" (remove it with: docker rm -f {name})")
        else:
            docker("rm", "-f", name, timeout=120)
            gone = docker("ps", "-a", "-q", "--filter", f"name=^{name}$").stdout.strip() == ""
            print(f"door_gate: container removed: {'yes' if gone else 'NO'}")
    if not a.keep:
        no_login_check(a.image, a.port, a.memory, zip_bytes, os.path.basename(a.zip))
    failed = [r for r in RESULTS if not r[1]]
    print(f"door_gate: {'PASS' if not failed else 'FAIL'} {len(RESULTS) - len(failed)}/{len(RESULTS)}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
