"""Build the installable plugin zip: dist/a0_pocket-v<version>.zip.

The zip holds one top-level folder `a0_pocket/` with forward-slash names (what Agent Zero's Plugin
Installer expects), and only the shipped files: no tests, scripts, git data or caches. After writing
it, the script reads plugin.yaml back from INSIDE the zip and checks its name and version.

  python scripts/build_zip.py [--out <folder>] [--generic-only]

The zip is refused when any file inside it fails the opsec sweep or still holds a red-drill marker.
`--out` writes a test zip somewhere other than dist/ (dist/ holds release artifacts only).
"""

from __future__ import annotations

import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "a0_pocket"
SHIPPED_FILES = ["plugin.yaml", "default_config.yaml", "hooks.py", "LICENSE", "README.md",
                 "AGENTS.md", "CONTRACT.md"]
SHIPPED_DIRS = ["api", "extensions", "helpers", "webui"]
SKIP = ("__pycache__", ".pyc")


def manifest_field(text: str, key: str) -> str:
    m = re.search(rf"^{key}:\s*(\S+)\s*$", text, re.M)
    return m.group(1) if m else ""


def entries() -> list[tuple[str, str]]:
    out = [(os.path.join(ROOT, f), f) for f in SHIPPED_FILES]
    for d in SHIPPED_DIRS:
        for base, dirs, files in os.walk(os.path.join(ROOT, d)):
            dirs[:] = sorted(x for x in dirs if x not in SKIP)
            for f in sorted(files):
                if f.endswith(SKIP):
                    continue
                path = os.path.join(base, f)
                out.append((path, os.path.relpath(path, ROOT).replace(os.sep, "/")))
    return out


def shipped_problems(zip_path: str) -> list[str]:
    """Every file inside the zip passes the opsec sweep, and no red-drill marker is left in it."""
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import opsec_sweep

    terms = opsec_sweep.load_terms()
    problems = [] if terms or "--generic-only" in sys.argv else [
        "no private terms file (set A0POCKET_SWEEP_TERMS, or pass --generic-only)"]
    marker = "RED " + "DRILL"
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():
            data = z.read(n)
            try:
                problems += opsec_sweep.scan_bytes(n, data, terms)[0]     # a binary is read too, never skipped
            except opsec_sweep.CannotRun as e:
                problems.append(f"{n}: {e}")
            text = data.decode("utf-8", errors="replace")
            if marker in text or "if False and " in text:
                problems.append(f"{n}: a red-drill marker is left in a shipped file")
    return problems


def main() -> int:
    with open(os.path.join(ROOT, "plugin.yaml"), encoding="utf-8") as f:
        version = manifest_field(f.read(), "version")
    if not version:
        print("build_zip: FAIL: no version in plugin.yaml")
        return 1
    out_dir = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(ROOT, "dist")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"{NAME}-v{version}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for path, arc in entries():
            z.write(path, f"{NAME}/{arc}")
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        inner = z.read(f"{NAME}/plugin.yaml").decode("utf-8")
    bad = [n for n in names if "\\" in n or not n.startswith(f"{NAME}/")]
    if bad or manifest_field(inner, "name") != NAME or manifest_field(inner, "version") != version:
        print(f"build_zip: FAIL: bad entries {bad[:3]} or plugin.yaml inside the zip is wrong")
        return 1
    problems = shipped_problems(out)
    if problems:
        print(f"build_zip: FAIL: the zip is NOT fit to ship ({len(problems)}):")
        for p in problems:
            print("  -", p)
        return 1
    print(f"build_zip: PASS {out} ({len(names)} files, name {NAME}, version {version})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
