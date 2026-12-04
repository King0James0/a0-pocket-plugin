"""opsec_sweep — no personal value may enter this public repo.

ONE file, byte-equal in both A0 Pocket repos (the plugin's tests/ and the app's tools/); change both together.
It flags:
- private and tailnet IPv4 addresses, `*.ts.net` names, Windows drive paths, `/home/<name>` and
  `/Users/<name>` folders, and Agent Zero's default port written as a number (a default port must
  come from pairing, never from the code);
- every term of a private terms file named by the env var A0POCKET_SWEEP_TERMS (one per line, `#`
  starts a comment). The file never enters the repo. It holds the maintainer's host names, user
  names, device serials and the like;
- FILE NAMES are scanned as well as contents;
- BINARY files are scanned too, never skipped. A file that is not UTF-8 text is read as raw bytes:
  its Latin-1 text and its UTF-16LE text are both scanned (that finds plain strings in any binary);
  a ZIP container (.jar, .aar, .apk, .zip) is opened and every member is scanned by the same rules,
  two levels deep; a PNG's text chunks (tEXt, zTXt, iTXt, compressed or not) are decoded and scanned.

  python <dir>/opsec_sweep.py                   # the tracked and untracked-not-ignored files
  python <dir>/opsec_sweep.py --staged [--message FILE]   # what `git commit` would record, BEFORE it runs:
                                                # every staged blob, the message, the author and committer
  python <dir>/opsec_sweep.py --history         # every commit's files AND message
  python <dir>/opsec_sweep.py --dir <folder>    # any folder (used by the planted control)
  add --generic-only only where no terms file can exist (CI)

It FAILS CLOSED: exit 2 when there is no terms file (unless --generic-only), when the terms file holds
no term, when it finds no file to scan, or when a file cannot be read.
Exit 0 = clean, 1 = a hit (each one printed as where: what matched, never the matched text), 2 = it could not run.
"""

from __future__ import annotations

import io
import ipaddress
import os
import re
import struct
import subprocess
import sys
import zipfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

IPV4 = re.compile(r"(?<![\d.])(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(?![\d.])")
GENERIC = [
    ("tailnet name", re.compile(r"[a-z0-9-]+\.ts\.net", re.I)),
    ("windows path", re.compile(r"\b[A-Za-z]:[\\/][A-Za-z0-9_]")),
    ("home folder", re.compile(r"/(?:home|Users)/(?!runner\b|user\b|<)[a-z][a-z0-9_.-]+", re.I)),
    ("default port", re.compile(r"(?<![\d.])" + str(50000 + 80) + r"(?![\d.])")),  # built, so this file passes itself
]
CGNAT = ipaddress.ip_network((0x64400000, 10))  # the shared range tailnets use; a number, so this file passes itself
PNG_SIG = b"\x89PNG\r\n\x1a\n"
UTF16_RUN = re.compile(rb"(?:[\x20-\x7e]\x00){4,}")
MAX_DEPTH = 2


class CannotRun(Exception):
    pass


def _private_ip(text: str) -> bool:
    for m in IPV4.finditer(text):
        try:
            ip = ipaddress.ip_address(m.group(1))
        except ValueError:
            continue
        if ip.is_loopback or ip.is_unspecified or ip.packed[0] == 0:   # 0.x.y.z is a version string here, never a host
            continue
        if ip.is_private or ip in CGNAT or ip.is_link_local:
            return True
    return False


def load_terms() -> list[str]:
    path = os.environ.get("A0POCKET_SWEEP_TERMS", "")
    if not path:
        return []
    try:
        with open(path, encoding="utf-8") as f:
            return [t.strip() for t in f if t.strip() and not t.strip().startswith("#")]
    except OSError as e:
        raise CannotRun(f"the terms file cannot be read ({type(e).__name__})")


def scan_text(label: str, text: str, terms: list[str]) -> list[str]:
    hits = []
    lowered = [t.lower() for t in terms]
    for no, line in enumerate(text.splitlines(), 1):
        if _private_ip(line):
            hits.append(f"{label}:{no}: private address")
        for name, rx in GENERIC:
            if rx.search(line):
                hits.append(f"{label}:{no}: {name}")
        low = line.lower()
        if any(t in low for t in lowered):
            hits.append(f"{label}:{no}: private term")
    return hits


def _png_texts(data: bytes) -> list[str]:
    """The text chunks of a PNG, decompressed. A broken chunk list ends the walk; the raw views still run."""
    out, pos = [], len(PNG_SIG)
    while pos + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        try:
            if kind == b"tEXt":
                out.append(body.decode("latin-1"))
            elif kind == b"zTXt":
                key, _, rest = body.partition(b"\x00")
                out.append(key.decode("latin-1") + "\n" + zlib.decompress(rest[1:]).decode("latin-1"))
            elif kind == b"iTXt":
                key, _, rest = body.partition(b"\x00")
                compressed, rest = rest[0], rest[2:]
                _lang, _, rest = rest.partition(b"\x00")
                _tkey, _, text = rest.partition(b"\x00")
                text = zlib.decompress(text) if compressed else text
                out.append(key.decode("latin-1") + "\n" + text.decode("utf-8", "replace"))
        except (zlib.error, IndexError):
            out.append("")
        if kind == b"IEND":
            break
    return out


def scan_bytes(label: str, data: bytes, terms: list[str], depth: int = 0) -> tuple[list[str], bool]:
    """(hits, was_binary)."""
    try:
        return scan_text(label, data.decode("utf-8"), terms), False
    except UnicodeDecodeError:
        pass
    hits = scan_text(f"{label} [bytes]", data.decode("latin-1"), terms)
    utf16 = "\n".join(m.group(0).decode("utf-16-le") for m in UTF16_RUN.finditer(data))
    hits += scan_text(f"{label} [utf-16]", utf16, terms)
    if data.startswith(PNG_SIG):
        for i, text in enumerate(_png_texts(data)):
            hits += scan_text(f"{label} [png text {i}]", text, terms)
    if depth < MAX_DEPTH and zipfile.is_zipfile(io.BytesIO(data)):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for info in z.infolist():
                    if info.is_dir():
                        continue
                    inner = f"{label}!{info.filename}"
                    hits += scan_text(inner + " [name]", info.filename, terms)
                    hits += scan_bytes(inner, z.read(info), terms, depth + 1)[0]
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
            raise CannotRun(f"{label}: a ZIP that cannot be opened ({type(e).__name__})")
    return hits, True


def _git(*args: str, cwd: str | None = None) -> str:
    return subprocess.run(["git", "-C", cwd or ROOT, *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=True, timeout=120).stdout


def _git_bytes(*args: str, cwd: str | None = None) -> bytes:
    return subprocess.run(["git", "-C", cwd or ROOT, *args], capture_output=True, check=True, timeout=120).stdout


def sweep_paths(paths: list[tuple[str, str]], terms: list[str]) -> tuple[list[str], int]:
    hits, binary = [], 0
    for label, path in paths:
        hits += scan_text(f"{label} [name]", label, terms)
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as e:
            raise CannotRun(f"{label}: cannot be read ({type(e).__name__})")
        h, was_binary = scan_bytes(label, data, terms)
        hits += h
        binary += was_binary
    return hits, binary


def tracked_files(root: str | None = None) -> list[tuple[str, str]]:
    root = root or ROOT
    names = [n for n in _git("ls-files", "-co", "--exclude-standard", cwd=root).splitlines() if n]
    return [(n, os.path.join(root, n)) for n in names if os.path.isfile(os.path.join(root, n))]


def dir_files(folder: str) -> list[tuple[str, str]]:
    out = []
    for base, _dirs, files in os.walk(folder):
        if ".git" in base.split(os.sep):
            continue
        for f in files:
            p = os.path.join(base, f)
            out.append((os.path.relpath(p, folder).replace(os.sep, "/"), p))
    return out


def sweep_staged(terms: list[str], message_file: str | None, root: str | None = None) -> tuple[list[str], int, int]:
    root = root or ROOT
    names = [n for n in _git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z", cwd=root).split("\0") if n]
    if not names and not message_file:
        raise CannotRun("nothing is staged")
    hits, binary = [], 0
    for n in names:
        hits += scan_text(f"{n} [name]", n, terms)
        h, was_binary = scan_bytes(f"{n} (staged)", _git_bytes("show", f":{n}", cwd=root), terms)
        hits += h
        binary += was_binary
    if message_file:
        try:
            with open(message_file, encoding="utf-8") as f:
                hits += scan_text("commit message", f.read(), terms)
        except OSError as e:
            raise CannotRun(f"the message file cannot be read ({type(e).__name__})")
    for ident in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):     # what git will write, env overrides too
        hits += scan_text(ident, _git("var", ident, cwd=root), terms)
    return hits, len(names), binary


def sweep_history(terms: list[str], root: str | None = None) -> tuple[list[str], int]:
    root = root or ROOT
    shas = _git("rev-list", "--all", cwd=root).split()
    if not shas:
        raise CannotRun("the repo has no commit")
    hits = []
    for sha in shas:
        hits += scan_text(f"{sha[:8]} message", _git("log", "-1", "--format=%an <%ae>%n%cn <%ce>%n%B", sha, cwd=root), terms)
        for n in [x for x in _git("show", "--format=", "--name-only", "-z", sha, cwd=root).split("\0") if x]:
            hits += scan_text(f"{sha[:8]} {n} [name]", n, terms)
            try:
                blob = _git_bytes("show", f"{sha}:{n}", cwd=root)
            except subprocess.CalledProcessError:
                continue                                    # the commit deleted it
            hits += scan_bytes(f"{sha[:8]} {n}", blob, terms)[0]
    return hits, len(shas)


def main(argv: list[str]) -> int:
    try:
        terms = load_terms()
        if not terms and "--generic-only" not in argv:
            why = "the terms file holds no term" if os.environ.get("A0POCKET_SWEEP_TERMS") else "no private terms file"
            print(f"opsec_sweep: CANNOT RUN: {why} (set A0POCKET_SWEEP_TERMS to the terms file, "
                  "or pass --generic-only where no terms file can exist)")
            return 2
        if "--history" in argv:
            hits, n = sweep_history(terms)
            scope = f"history, {n} commits"
        elif "--staged" in argv:
            msg = argv[argv.index("--message") + 1] if "--message" in argv else None
            hits, n, binary = sweep_staged(terms, msg)
            scope = f"staged, {n} files ({binary} binary)" + (", the message" if msg else "")
        else:
            if "--dir" in argv:
                folder = argv[argv.index("--dir") + 1]
                paths, where = dir_files(folder), folder
            else:
                paths, where = tracked_files(), "tracked files"
            if not paths:
                print(f"opsec_sweep: CANNOT RUN: no file to scan in {where}")
                return 2
            hits, binary = sweep_paths(paths, terms)
            scope = f"{where}, {len(paths)} files ({binary} binary)"
    except CannotRun as e:
        print(f"opsec_sweep: CANNOT RUN: {e}")
        return 2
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
