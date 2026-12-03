"""smoke_opsec_sweep — the planted control: the sweep must CATCH a planted personal value of each
kind, and must pass a clean folder. A sweep that passes everything proves nothing.

Standalone: `python tests/smoke_opsec_sweep.py` (no Agent Zero needed)."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import opsec_sweep  # noqa: E402

# Each plant is built from pieces, so this file itself never holds a value the sweep flags.
PLANTS = {
    "lan.txt": "server = 192.168." + "7.20",
    "tailnet_ip.txt": "addr 100.101." + "102.103",
    "tailnet_name.txt": "box.example-tail" + ".ts" + ".net",
    "winpath.txt": "copied from C" + ":\\Users\\someone\\x",
    "home.txt": "see /ho" + "me/someone/notes",
    "term.txt": "the host is planted-" + "term-xyz today",
}
CLEAN = "localhost 127.0.0.1 and 0.0.0.0 and https://example.com/a and /home/<user>/ are fine"


def main():
    fails = []
    saved = os.environ.get("A0POCKET_SWEEP_TERMS")
    with tempfile.TemporaryDirectory() as tmp:
        terms = os.path.join(tmp, "terms.txt")
        with open(terms, "w", encoding="utf-8") as f:
            f.write("# private\nplanted-" + "term-xyz\n")
        os.environ["A0POCKET_SWEEP_TERMS"] = terms
        try:
            for name, text in PLANTS.items():
                d = os.path.join(tmp, "plant_" + name)
                os.makedirs(d)
                with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                    f.write(text + "\n")
                if opsec_sweep.main(["--dir", d]) != 1:
                    fails.append(f"planted value NOT caught: {name}")
            d = os.path.join(tmp, "clean")
            os.makedirs(d)
            with open(os.path.join(d, "ok.txt"), "w", encoding="utf-8") as f:
                f.write(CLEAN + "\n")
            if opsec_sweep.main(["--dir", d]) != 0:
                fails.append("clean folder was flagged")
        finally:
            if saved is None:
                os.environ.pop("A0POCKET_SWEEP_TERMS", None)
            else:
                os.environ["A0POCKET_SWEEP_TERMS"] = saved
    if fails:
        print("smoke_opsec_sweep: FAIL")
        for f in fails:
            print("  -", f)
        return 1
    print(f"smoke_opsec_sweep: PASS ({len(PLANTS)} planted values caught, clean folder passed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
