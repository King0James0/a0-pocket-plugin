"""smoke_contract — the version handshake and CONTRACT.md stay in step with the code.

Checks: (1) the same MAJOR passes, an older and a newer MAJOR each get a 409 whose sentence names
both versions and the side to update; no header passes only on a discovery route; a malformed
header is a 400. (2) CONTRACT.md's version line equals CONTRACT_VERSION. (3) every route file
under api/ has a "### METHOD name" heading (name in backticks) in CONTRACT.md with the same
methods, and every heading has a route file.

Standalone: `python tests/smoke_contract.py` (no Agent Zero needed)."""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from helpers import contract  # noqa: E402


def check_handshake(fails):
    v = contract.CONTRACT_VERSION
    major = int(v.split(".")[0])
    if contract.check(v, "9.9.9") is not None:
        fails.append("CONTROL: the same version was refused")
    if contract.check(f"{major}.7", "9.9.9") is not None:
        fails.append("CONTROL: the same MAJOR with another MINOR was refused")
    for client, side in ((f"{major - 1}.0", "app"), (f"{major + 1}.0", "plugin")):
        r = contract.check(client, "9.9.9")
        if not r or r["status"] != 409 or r["code"] != "contract_mismatch":
            fails.append(f"{client}: not refused with 409 contract_mismatch: {r}")
            continue
        msg = r["message"]
        for need in (client, v, "9.9.9", f"Update the A0 Pocket {side}"):
            if need not in msg:
                fails.append(f"{client}: the sentence lacks {need!r}: {msg}")
    r = contract.check(None, "9.9.9")
    if not r or r["status"] != 400 or r["code"] != "contract_missing":
        fails.append(f"no header on a normal route: not 400 contract_missing: {r}")
    if contract.check(None, "9.9.9", discovery=True) is not None:
        fails.append("no header on a discovery route was refused")
    for bad in ("1", "one.zero", "1.0.0", "1.x"):
        r = contract.check(bad, "9.9.9")
        if not r or r["status"] != 400 or r["code"] != "contract_invalid":
            fails.append(f"{bad!r}: not 400 contract_invalid: {r}")


def route_files(sockets=None):
    """The phone routes (api/v1). The pairing page's handler (api/admin) is not in the contract.
    A socket handler (a WsHandler, not an HTTP route) goes to `sockets` instead."""
    out = {}
    v1 = os.path.join(ROOT, "api", "v1")
    for base, _dirs, files in os.walk(v1):
        for f in files:
            if not f.endswith(".py") or f.startswith("_"):
                continue
            path = os.path.join(base, f)
            rel = os.path.relpath(path, v1).replace(os.sep, "/")[:-3]
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            if re.search(r"^class \w+\(WsHandler\)", text, re.M):
                if sockets is not None:
                    sockets.append(rel)
                continue
            m = re.search(r"def get_methods\(cls\)[^\n]*\n\s*return \[([^\]]*)\]", text)
            methods = sorted(re.findall(r"\"([A-Z]+)\"", m.group(1))) if m else ["POST"]
            out[rel] = methods
    return out


def check_contract_file(fails):
    with open(os.path.join(ROOT, "CONTRACT.md"), encoding="utf-8") as f:
        text = f.read()
    m = re.search(r"^Contract version: (\S+)$", text, re.M)
    if not m or m.group(1) != contract.CONTRACT_VERSION:
        fails.append(f"CONTRACT.md version {m.group(1) if m else None} != code {contract.CONTRACT_VERSION}")
    documented = {}
    for methods, name in re.findall(r"^### `([A-Z, ]+) ([a-z0-9_/]+)`", text, re.M):
        documented[name] = sorted(x.strip() for x in methods.split(","))
    sockets = []
    files = route_files(sockets)
    socket_section = re.search(r"^### The live socket.*?(?=^### |\Z)", text, re.M | re.S)
    for name in sockets:
        if not socket_section or f"plugins/a0_pocket/v1/{name}" not in socket_section.group(0):
            fails.append(f"socket file {name}: no '### The live socket' section naming plugins/a0_pocket/v1/{name}")
    for name, methods in files.items():
        if name not in documented:
            fails.append(f"route file {name} has no heading in CONTRACT.md")
        elif documented[name] != methods:
            fails.append(f"{name}: CONTRACT.md says {documented[name]}, the code says {methods}")
    for name in documented:
        if name not in files:
            fails.append(f"CONTRACT.md documents {name}, but no route file exists")
    return len(files) + len(sockets)


def main():
    fails = []
    check_handshake(fails)
    n = check_contract_file(fails)
    if fails:
        print("smoke_contract: FAIL")
        for f in fails:
            print("  -", f)
        return 1
    print(f"smoke_contract: PASS (handshake both ways; {n} route file(s) match CONTRACT.md)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
