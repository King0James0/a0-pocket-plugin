"""smoke_build_zip — the zip check refuses a shipped file with a red-drill marker or a personal
value, and passes a clean zip (the CONTROL).

Standalone: `python tests/smoke_build_zip.py` (no Agent Zero needed)."""

import os
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import build_zip  # noqa: E402

CASES = {
    "drill marker": "x = 1  # RED " + "DRILL\n",
    "disabled guard": "    if False and " + "problem:\n",
    "private address": "host = 10.1." + "2.3\n",
}


def make_zip(folder: str, text: str) -> str:
    path = os.path.join(folder, f"case{len(os.listdir(folder))}.zip")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("a0_pocket/helpers/x.py", text)
    return path


def main():
    fails = []
    saved_argv = sys.argv
    sys.argv = [saved_argv[0], "--generic-only"]
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in CASES.items():
                if not build_zip.shipped_problems(make_zip(tmp, text)):
                    fails.append(f"{name}: the zip check did NOT refuse it")
            if build_zip.shipped_problems(make_zip(tmp, "x = 1\n")):
                fails.append("CONTROL: a clean zip was refused")
    finally:
        sys.argv = saved_argv
    if fails:
        print("smoke_build_zip: FAIL")
        for f in fails:
            print("  -", f)
        return 1
    print(f"smoke_build_zip: PASS ({len(CASES)} bad zips refused, clean zip passed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
