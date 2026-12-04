"""smoke_release_gate — the release gate runs the versions README.md promises, and reads its lines.

Checks: (1) README.md's "Agent Zero X.Y or newer" line names exactly the version in
scripts/release_gate.py SUPPORTED (a promise the gate does not test is a promise nobody keeps).
(2) The gate's route-line pattern reads a door_gate PASS and FAIL route line, and CONTROL does not
take a non-route line for one.

Standalone: `python tests/smoke_release_gate.py` (no Docker needed)."""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import release_gate  # noqa: E402

LINE = release_gate.ROUTE_LINE


def main():
    fails = []
    readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    promised = re.findall(r"Agent Zero (\d+\.\d+) or newer", readme)
    want = [f"agent0ai/agent-zero:v{v}" for v in promised]
    if not promised:
        fails.append("README.md has no 'Agent Zero X.Y or newer' line")
    elif want != release_gate.SUPPORTED:
        fails.append(f"README.md promises {want}, the gate runs {release_gate.SUPPORTED}")
    m = LINE.match("FAIL route: POST chat_pause — 200 {'ok': True}")
    if not m or m.groups() != ("FAIL", "POST chat_pause"):
        fails.append(f"a FAIL route line was not read: {m and m.groups()}")
    m = LINE.match("PASS route: WS /ws hello + subscribe")
    if not m or m.group(2) != "WS /ws hello + subscribe":
        fails.append("a PASS route line with no detail was not read")
    if LINE.match("PASS chat pause: CONTROL pause and unpause answer the new state"):
        fails.append("CONTROL: a non-route line was read as a route line")
    if fails:
        print("smoke_release_gate: FAIL\n  " + "\n  ".join(fails))
        return 1
    print(f"smoke_release_gate: PASS (README promises {promised}, the gate runs {release_gate.SUPPORTED})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
