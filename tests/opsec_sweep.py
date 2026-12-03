"""opsec_sweep — no personal value may enter this public repo.

Scans text for: private and tailnet IPv4 addresses, `*.ts.net` names, Windows drive paths, home
folders under `/home/<name>` or `/Users/<name>`, and every term in a private terms file whose path
is in the env var A0POCKET_SWEEP_TERMS (one term per line; the file never enters the repo). The
terms file holds the maintainer's own host names, user names and the like; without it only the
generic patterns run, and the sweep says so.

  python tests/opsec_sweep.py                 # the tracked files of this repo
  python tests/opsec_sweep.py --history       # every commit's diff AND message
  python tests/opsec_sweep.py --dir <folder>  # any folder (used by the planted control)
  add --generic-only to run with no terms file (CI); without it a missing terms file is exit 2

Exit 0 = clean, 1 = a hit (each one printed as file:line: what matched), 2 = the sweep could not run.
"""

from __future__ import annotations

import ipaddress
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

IPV4 = re.compile(r"(?<![\d.])(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(?![\d.])")
GENERIC = [
    ("tailnet name", re.compile(r"[a-z0-9-]+\.ts\.net", re.I)),
    ("windows path", re.compile(r"\b[A-Za-z]:[\\/][A-Za-z0-9_]")),
    ("home folder", re.compile(r"/(?:home|Users)/(?!runner\b|user\b|<)[a-z][a-z0-9_.-]+", re.I)),
]
CGNAT = ipaddress.ip_network((0x64400000, 10))  # the shared range tailnets use; written as a number so this file passes itself


def _private_ip(text: str) -> str | None:
    for m in IPV4.finditer(text):
        try:
            ip = ipaddress.ip_address(m.group(1))
        except ValueError:
            continue
        if ip.is_loopback or ip.is_unspecified:
            continue
        if ip.is_private or ip in CGNAT or ip.is_link_local:
            return m.group(1)
    return None


def load_terms() -> list[str]:
    path = os.environ.get("A0POCKET_SWEEP_TERMS", "")
    if not path:
        return []
    with open(path, encoding="utf-8") as f:
        return [t.strip() for t in f if t.strip() and not t.startswith("#")]


def scan_text(label: str, text: str, terms: list[str]) -> list[str]:
    hits = []
    lowered_terms = [t.lower() for t in terms]
    for no, line in enumerate(text.splitlines(), 1):
        ip = _private_ip(line)
        if ip:
            hits.append(f"{label}:{no}: private address")
        for name, rx in GENERIC:
            if rx.search(line):
                hits.append(f"{label}:{no}: {name}")
        low = line.lower()
        for t in lowered_terms:
            if t in low:
                hits.append(f"{label}:{no}: private term")
    return hits


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (UnicodeDecodeError, OSError):
        return None


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", "-C", ROOT, *args], capture_output=True, text=True, encoding="utf-8",
        errors="replace", check=True, timeout=120,
    ).stdout


def sweep_files(paths: list[tuple[str, str]], terms: list[str]) -> list[str]:
    hits = []
    for label, path in paths:
        text = _read(path)
        if text is not None:
            hits += scan_text(label, text, terms)
    return hits


def tracked_files() -> list[tuple[str, str]]:
    names = [n for n in _git("ls-files", "-co", "--exclude-standard").splitlines() if n]
    return [(n, os.path.join(ROOT, n)) for n in names if os.path.isfile(os.path.join(ROOT, n))]


def dir_files(folder: str) -> list[tuple[str, str]]:
    out = []
    for base, _dirs, files in os.walk(folder):
        if ".git" in base.split(os.sep):
            continue
        for f in files:
            p = os.path.join(base, f)
            out.append((os.path.relpath(p, folder), p))
    return out


def sweep_history(terms: list[str]) -> list[str]:
    hits = []
    for sha in _git("rev-list", "--all").split():
        message = _git("log", "-1", "--format=%an <%ae>%n%cn <%ce>%n%B", sha)
        hits += scan_text(f"{sha[:8]} message", message, terms)
        diff = _git("show", "--format=", "--no-color", sha)
        hits += scan_text(f"{sha[:8]} diff", diff, terms)
    return hits


def main(argv: list[str]) -> int:
    try:
        terms = load_terms()
        if not terms and "--generic-only" not in argv:
            print("opsec_sweep: CANNOT RUN: no private terms (set A0POCKET_SWEEP_TERMS to the "
                  "terms file, or pass --generic-only where no terms file can exist)")
            return 2
        if "--history" in argv:
            hits = sweep_history(terms)
            scope = "history"
        elif "--dir" in argv:
            folder = argv[argv.index("--dir") + 1]
            paths = dir_files(folder)
            if not paths:
                print(f"opsec_sweep: CANNOT RUN: no file to scan in {folder}")
                return 2
            hits = sweep_files(paths, terms)
            scope = f"{folder}, {len(paths)} files"
        else:
            paths = tracked_files()
            if not paths:
                print("opsec_sweep: CANNOT RUN: git listed no file")
                return 2
            hits = sweep_files(paths, terms)
            scope = f"tracked files, {len(paths)} files"
    except Exception as e:
        print(f"opsec_sweep: CANNOT RUN: {type(e).__name__}: {e}")
        return 2
    note = f"{len(terms)} private terms" if terms else "NO private terms file (generic patterns only)"
    if hits:
        print(f"opsec_sweep: FAIL ({scope}; {note}): {len(hits)} hit(s)")
        for h in hits:
            print("  -", h)
        return 1
    print(f"opsec_sweep: PASS ({scope}; {note})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
