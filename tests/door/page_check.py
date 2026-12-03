"""page_check — the pairing PAGE in a real, freshly started browser, INSIDE the throwaway container.

The door gate pipes this file to the container's framework Python (`python - <user> <password>`).
It drives the container's own Chrome through the DevTools protocol (the `websockets` package of
Agent Zero's framework venv). Standard library otherwise. It prints ONE JSON line of findings.

It opens the web UI twice: through a forwarder on a NON-default port (18080) and on the default
port (80, the CONTROL), logs in, opens the A0 Pocket page the way the Plugins list does, makes a
code, and reads what a user sees: the address field, the https sentence, the QR box, the no-login
warning, and every page error.
"""

from __future__ import annotations

import asyncio
import glob
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

import websockets

FORWARD_PORT = 18080
DEBUG_PORT = 9333
TYPED = "https://pocket.example:8443"


def forward(listen_port: int, target_port: int) -> None:
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", listen_port))
    server.listen(32)

    def pipe(a, b):
        try:
            while True:
                data = a.recv(65536)
                if not data:
                    break
                b.sendall(data)
        except OSError:
            pass
        finally:
            for s in (a, b):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def accept():
        while True:
            client, _ = server.accept()
            upstream = socket.create_connection(("127.0.0.1", target_port))
            threading.Thread(target=pipe, args=(client, upstream), daemon=True).start()
            threading.Thread(target=pipe, args=(upstream, client), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()


class Page:
    def __init__(self, ws):
        self.ws, self.next_id, self.errors = ws, 0, []

    async def send(self, method: str, params: dict | None = None) -> dict:
        self.next_id += 1
        my_id = self.next_id
        await self.ws.send(json.dumps({"id": my_id, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(await asyncio.wait_for(self.ws.recv(), 30))
            if msg.get("method") == "Runtime.exceptionThrown":
                d = msg["params"]["exceptionDetails"]
                self.errors.append((d.get("exception", {}).get("description") or d.get("text", ""))[:200])
            elif msg.get("method") == "Runtime.consoleAPICalled" and msg["params"].get("type") == "error":
                self.errors.append(" ".join(str(a.get("value", a.get("description", "")))
                                            for a in msg["params"].get("args", []))[:200])
            if msg.get("id") == my_id:
                return msg.get("result", {})

    async def js(self, expression: str):
        r = await self.send("Runtime.evaluate", {"expression": expression, "awaitPromise": True,
                                                 "returnByValue": True})
        return r.get("result", {}).get("value")

    async def until(self, expression: str, seconds: float = 30) -> bool:
        end = time.time() + seconds
        while time.time() < end:
            if await self.js(expression):
                return True
            await asyncio.sleep(0.3)
        return False

    async def drawn(self, el_id: str) -> dict:
        """What the SCREEN shows in the element: a screenshot of its box, read back pixel by pixel in
        the page. A drawn QR has dark and light pixels, each 20-80 % of the box. A DOM child or a
        data attribute only says the code ran, not that anything was painted."""
        box = await self.js(f"(() => {{ const e = document.getElementById('{el_id}'); e.scrollIntoView(); "
                            "const r = e.getBoundingClientRect(); "
                            "return {x: r.x + scrollX, y: r.y + scrollY, width: r.width, height: r.height}; })()")
        if not box or box["width"] < 50 or box["height"] < 50:
            return {"box": box}
        shot = await self.send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": True,
                                                        "clip": {**box, "scale": 1}})
        counts = await self.js(
            "new Promise(ok => { const i = new Image(); i.onload = () => { "
            "const c = document.createElement('canvas'); c.width = i.width; c.height = i.height; "
            "const g = c.getContext('2d'); g.drawImage(i, 0, 0); "
            "const d = g.getImageData(0, 0, c.width, c.height).data; let dark = 0, light = 0; "
            "for (let k = 0; k < d.length; k += 4) { const v = (d[k] + d[k + 1] + d[k + 2]) / 3; "
            "if (v < 64) dark++; else if (v > 192) light++; } ok({dark, light, total: d.length / 4}); }; "
            f"i.onerror = () => ok({{error: 'png'}}); i.src = 'data:image/png;base64,{shot.get('data', '')}'; }})")
        return {"box": box, **(counts or {})}

    async def goto(self, url: str) -> None:
        await self.send("Page.navigate", {"url": url})
        await self.until("document.readyState === 'complete'")


async def check(port: int, user: str, password: str) -> dict:
    base = f"http://127.0.0.1:{port}"
    new_tab = urllib.request.Request(f"http://127.0.0.1:{DEBUG_PORT}/json/new?about:blank", method="PUT")
    with urllib.request.urlopen(new_tab, timeout=10) as r:
        target = json.loads(r.read())
    out: dict = {"port": port}
    async with websockets.connect(target["webSocketDebuggerUrl"], max_size=None) as ws:
        page = Page(ws)
        await page.send("Page.enable")
        await page.send("Runtime.enable")
        await page.goto(base + "/login")
        if user:
            status = await page.js(
                "fetch('/login', {method: 'POST', credentials: 'same-origin', body: new "
                f"URLSearchParams({{username: {json.dumps(user)}, password: {json.dumps(password)}}})"
                "}).then(r => r.status)")
            out["login_status"] = status
        await page.goto(base + "/")
        out["ui_ready"] = await page.until(
            "typeof globalThis.openModal === 'function' && !!globalThis.QRCode && !!globalThis.Alpine", 60)
        # The user's own path: the Plugins list first, then our page. Agent Zero v3 throws a RangeError in
        # Alpine on the FIRST modal of every session, whatever page it shows (its own pages too; measured).
        # So the list's errors are kept apart, and only errors after our page opens count against it.
        await page.js("globalThis.openModal('components/plugins/list/plugin-list.html'); true")
        out["plugins_list_open"] = await page.until("document.querySelectorAll('.modal').length > 0", 30)
        await asyncio.sleep(1)
        await page.js("globalThis.closeModal?.(); true")
        await asyncio.sleep(1)
        out["plugins_list_errors"] = list(page.errors)
        page.errors.clear()
        await page.js("globalThis.openModal('/plugins/a0_pocket/webui/main.html'); true")
        out["page_open"] = await page.until(
            "!!document.getElementById('a0pocket-url') && Alpine.store('a0pocketPair')?.loaded === true", 30)

        def visible(el_id: str) -> str:
            return f"(() => {{ const e = document.getElementById('{el_id}'); return !!e && e.offsetParent !== null; }})()"

        out["field"] = await page.js("document.getElementById('a0pocket-url')?.value")
        out["https_sentence_shown"] = await page.js(visible("a0pocket-https"))
        out["no_login_warning_shown"] = await page.js(visible("a0pocket-no-login"))
        await page.js("document.getElementById('a0pocket-make').click(); true")
        await page.until("(document.getElementById('a0pocket-code')?.textContent || '').length === 9", 15)
        out["code"] = await page.js("document.getElementById('a0pocket-code')?.textContent")
        await asyncio.sleep(0.5)
        out["qr_for_http"] = await page.js(
            "(() => { const e = document.getElementById('a0pocket-qr'); "
            "return {shown: e.offsetParent !== null, children: e.children.length, "
            "payload: e.getAttribute('data-payload')}; })()")
        await page.js(
            "(() => { const e = document.getElementById('a0pocket-url'); e.value = "
            f"{json.dumps(TYPED)}; e.dispatchEvent(new Event('input', {{bubbles: true}})); }})(); true")
        await page.until("!!document.getElementById('a0pocket-qr').getAttribute('data-payload')", 10)
        await asyncio.sleep(0.5)
        out["qr_for_https"] = await page.js(
            "(() => { const e = document.getElementById('a0pocket-qr'); "
            "return {shown: e.offsetParent !== null, children: e.children.length, "
            "payload: e.getAttribute('data-payload')}; })()")
        out["https_sentence_after_typing"] = await page.js(visible("a0pocket-https"))
        out["qr_drawn"] = await page.drawn("a0pocket-qr")
        out["page_errors"] = list(page.errors)
        await page.js("setTimeout(() => { throw new Error('a0pocket planted probe'); }, 0); true")
        await asyncio.sleep(0.5)
        await page.js("true")
        out["planted_error_caught"] = any("a0pocket planted probe" in e for e in page.errors)
    return out


async def main(user: str, password: str) -> None:
    chrome = sorted(glob.glob("/a0/tmp/playwright/chromium-*/chrome-linux64/chrome"))
    if not chrome and shutil.which("chromium"):    # Agent Zero v3: Debian's chromium (door_gate installs it)
        chrome = [shutil.which("chromium")]
    if not chrome:
        print(json.dumps({"error": "no Chrome found in the container"}))
        return
    profile = tempfile.mkdtemp(prefix="a0pocket-page-")
    proc = subprocess.Popen(
        [chrome[-1], "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={profile}",
         f"--remote-debugging-port={DEBUG_PORT}", "--remote-allow-origins=*", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{DEBUG_PORT}/json/version", timeout=2).read()
                break
            except OSError:
                time.sleep(0.5)
        forward(FORWARD_PORT, 80)
        version = subprocess.run([chrome[-1], "--version"], capture_output=True, text=True, timeout=30)
        results = {"browser": f"{chrome[-1]}: {version.stdout.strip()[:80]}",
                   "other_port": await check(FORWARD_PORT, user, password),
                   "default_port": await check(80, user, password)}
        print(json.dumps(results))
    finally:
        proc.kill()
        proc.wait(10)
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    args = sys.argv[1:] + ["", ""]
    asyncio.run(main(args[0], args[1]))
