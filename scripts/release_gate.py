"""release_gate — plan P6: the release gate. ONE command, run on a machine with Docker:

  python scripts/release_gate.py [--port 50090] [--memory 4g] [--image IMAGE ...] [--generic-only]

1. Builds the zip (scripts/build_zip.py) from the committed version in plugin.yaml.
2. For each image, ONE AT A TIME (one throwaway container at a time): runs tests/door/door_gate.py,
   which starts a throwaway Agent Zero, installs the zip, runs every check and the per-route lines
   (tests/door/route_lines.py), and removes the container.
3. Prints one summary line per image and per route, then `release_gate: PASS` or `FAIL`.

The images: every Agent Zero version README.md names as supported (SUPPORTED below; kept equal to
README.md by tests/smoke_release_gate.py) plus `latest`. Two tags that point at the SAME image (the
same digest) run once, and the line says so.
Exit 0 only when every image passes.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUPPORTED = ["agent0ai/agent-zero:v2.16"]
LATEST = "agent0ai/agent-zero:latest"
ROUTE_LINE = re.compile(r"(PASS|FAIL) route: (.+?)(?: — |$)")      # a door_gate route line


def version() -> str:
    text = open(os.path.join(ROOT, "plugin.yaml"), encoding="utf-8").read()
    m = re.search(r"^version:\s*['\"]?([0-9][^\s'\"]*)", text, re.M)
    return m.group(1) if m else ""


def digest(image: str) -> str:
    """The image's content digest after a pull, or "" when it cannot be read."""
    subprocess.run(["docker", "pull", "-q", image], capture_output=True, text=True, timeout=1800)
    out = subprocess.run(["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", image],
                         capture_output=True, text=True, timeout=60).stdout
    found = re.findall(r"@(sha256:[0-9a-f]{64})", out)
    return found[0] if found else ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=50090)
    ap.add_argument("--memory", default="4g")
    ap.add_argument("--image", action="append", help="run only these images (default: SUPPORTED + latest)")
    ap.add_argument("--generic-only", action="store_true",
                    help="build the zip with no private terms file (passed to scripts/build_zip.py)")
    args = ap.parse_args()

    v = version()
    built = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "build_zip.py")]
                           + (["--generic-only"] if args.generic_only else []), timeout=300)
    zip_path = os.path.join(ROOT, "dist", f"a0_pocket-v{v}.zip")
    if built.returncode != 0 or not v or not os.path.isfile(zip_path):
        print(f"release_gate: FAIL could not build {zip_path}")
        return 1

    images = args.image or SUPPORTED + [LATEST]
    seen: dict[str, str] = {}
    summary, routes, failed = [], {}, False
    for image in images:
        d = digest(image)
        if d and d in seen:
            summary.append(f"GATE SAME {image} is the same image as {seen[d]} ({d[:19]}...): not run twice")
            continue
        if d:
            seen[d] = image
        p = subprocess.Popen([sys.executable, os.path.join(ROOT, "tests", "door", "door_gate.py"), "--zip", zip_path,
                              "--image", image, "--port", str(args.port), "--memory", args.memory],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        last = ""
        for line in p.stdout:
            print(line, end="", flush=True)
            m = ROUTE_LINE.match(line.rstrip("\n"))
            if m:
                routes.setdefault(m.group(2), {})[image] = m.group(1)
            if line.startswith("door_gate: "):
                last = line.strip()
        rc = p.wait()
        ok = rc == 0 and last.startswith("door_gate: PASS")
        failed |= not ok
        summary.append(f"GATE {'PASS' if ok else 'FAIL'} {image} {d[:19] + '...' if d else '(digest unknown)'}: "
                       f"{last or f'door_gate exit {rc}, no summary line'}")

    print("\n== release gate ==")
    for line in summary:
        print(line)
    for route in sorted(routes):
        cells = " ".join(f"{img.split(':')[-1]}={res}" for img, res in routes[route].items())
        print(f"{'FAIL' if 'FAIL' in routes[route].values() else 'PASS'} {route} [{cells}]")
    if not routes:
        print("FAIL no route lines were printed (tests/door/route_lines.py did not run)")
        failed = True
    print(f"release_gate: {'FAIL' if failed else 'PASS'} v{v} on {len(images)} image(s)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
