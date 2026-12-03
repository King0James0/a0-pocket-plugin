"""The per-commit suite: every unit smoke, then the opsec sweep over the tracked files.

  python tests/run_all.py

No Agent Zero needed. Exit 0 only when every part passes."""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PARTS = ["smoke_contract.py", "smoke_opsec_sweep.py", "smoke_build_zip.py", "smoke_release_gate.py", "opsec_sweep.py"]


def main():
    failed = []
    for part in PARTS:
        rc = subprocess.run([sys.executable, os.path.join(HERE, part)], timeout=600).returncode
        if rc != 0:
            failed.append(f"{part} (exit {rc})")
    if failed:
        print(f"run_all: FAIL {len(PARTS) - len(failed)}/{len(PARTS)}: " + ", ".join(failed))
        return 1
    print(f"run_all: PASS {len(PARTS)}/{len(PARTS)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
