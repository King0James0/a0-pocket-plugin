"""smoke_build_zip — the zip check refuses a shipped file with a red-drill marker or a personal
value (also one inside a shipped PNG's compressed text chunk), and passes a clean zip with a clean PNG
(the CONTROL).

Standalone: `python tests/smoke_build_zip.py` (no Agent Zero needed)."""

import os
import struct
import sys
import tempfile
import zipfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_zip  # noqa: E402

CASES = {
    "drill marker": "x = 1  # RED " + "DRILL\n",
    "disabled guard": "    if False and " + "problem:\n",
    "private address": "host = 10.1." + "2.3\n",
}


def make_zip(folder: str, text: str, png_text: bytes = b"Software\x00demo") -> str:
    path = os.path.join(folder, f"case{len(os.listdir(folder))}.zip")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("a0_pocket/helpers/x.py", text)
        z.writestr("a0_pocket/webui/thumbnail.png", png(png_text))
    return path


def png(ztxt: bytes) -> bytes:
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    key, _, value = ztxt.partition(b"\x00")
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)) +
            chunk(b"zTXt", key + b"\x00\x00" + zlib.compress(value)) + chunk(b"IDAT", zlib.compress(b"\x00\x00")) +
            chunk(b"IEND", b""))


def main():
    fails = []
    saved_argv = sys.argv
    sys.argv = [saved_argv[0], "--generic-only"]
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in CASES.items():
                if not build_zip.shipped_problems(make_zip(tmp, text)):
                    fails.append(f"{name}: the zip check did NOT refuse it")
            if not build_zip.shipped_problems(make_zip(tmp, "x = 1\n", b"Comment\x00host 10.1." + b"2.3")):
                fails.append("private address in a shipped PNG's zTXt chunk: the zip check did NOT refuse it")
            if build_zip.shipped_problems(make_zip(tmp, "x = 1\n")):
                fails.append("CONTROL: a clean zip (with a clean PNG) was refused")
    finally:
        sys.argv = saved_argv
    if fails:
        print("smoke_build_zip: FAIL")
        for f in fails:
            print("  -", f)
        return 1
    print(f"smoke_build_zip: PASS ({len(CASES) + 1} bad zips refused (one in a PNG text chunk), clean zip passed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
