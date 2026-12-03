"""smoke_opsec_sweep — the planted control: the sweep must CATCH a planted personal value of each
kind, and must pass a clean folder. A sweep that passes everything proves nothing.

Standalone: `python tests/smoke_opsec_sweep.py` (no Agent Zero needed)."""

import contextlib
import io
import os
import subprocess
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
    "version_and_lan.txt": "release 0.9.8.2 on 10.1." + "2.3",   # the 0.x skip must not hide the line's address
}
CLEAN = ("localhost 127.0.0.1 and 0.0.0.0 and https://example.com/a and /home/<user>/ are fine; "
         "so is the version 0.9.8.2")
NOT_UTF8 = b"\x89PNG\r\n\x1a\n\xff\xfe" + bytes(8)                  # a binary file: pick B stops on it


def captured(*argv) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = opsec_sweep.main(list(argv))
    return rc, out.getvalue()


def not_utf8_case(tmp) -> list[str]:
    """Pick B: a folder with one binary file is exit 2 naming that file; CONTROL the same folder without
    it passes, so the 2 comes from the binary file and not from something else."""
    d = os.path.join(tmp, "not_utf8")
    os.makedirs(d)
    with open(os.path.join(d, "ok.txt"), "w", encoding="utf-8") as f:
        f.write(CLEAN + "\n")
    with open(os.path.join(d, "blob.bin"), "wb") as f:
        f.write(NOT_UTF8)
    rc, text = captured("--dir", d)
    fails = []
    if rc != 2 or "blob.bin is not UTF-8" not in text:
        fails.append(f"a non-UTF-8 file did not stop the sweep with its name: rc={rc} {text.strip()[:100]}")
    os.remove(os.path.join(d, "blob.bin"))
    if captured("--dir", d)[0] != 0:
        fails.append("CONTROL: the folder without the binary file was not clean")
    return fails


def staged_cases(tmp) -> list[str]:
    """--staged in a throwaway repo: it fails closed on nothing staged FOR THAT REASON, passes a clean
    staged file, and catches a plant in a staged file, the message and the git identity. A staged
    binary blob stops it (pick B)."""
    fails = []
    repo = os.path.join(tmp, "repo")
    os.makedirs(repo)

    def git(*args):
        subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True)

    def run(*argv):
        return captured("--staged", *argv)

    git("init", "-q")
    git("config", "user.name", "Example")
    git("config", "user.email", "example@users.noreply.github.com")
    env = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_"))}
    saved_root, opsec_sweep.ROOT = opsec_sweep.ROOT, repo
    try:
        rc, text = run()
        if rc != 2 or "nothing is staged" not in text:          # exit 2 for ANOTHER reason is a vacuous pass
            fails.append(f"--staged with nothing staged did not fail closed for that reason: {text.strip()[:100]}")
        with open(os.path.join(repo, "a.txt"), "w", encoding="utf-8") as f:
            f.write(CLEAN + "\n")
        git("add", "a.txt")
        if run()[0] != 0:
            fails.append("CONTROL: --staged flagged a clean staged file")
        msg = os.path.join(tmp, "msg.txt")
        with open(msg, "w", encoding="utf-8") as f:
            f.write("Add the chat routes (planted-" + "term-xyz)\n")
        if run("--message", msg)[0] != 1:
            fails.append("--staged did not catch a plant in the commit MESSAGE")
        git("config", "user.name", "planted-" + "term-xyz")
        if run()[0] != 1:
            fails.append("--staged did not catch a plant in the git identity")
        git("config", "user.name", "Example")
        with open(os.path.join(repo, "b.txt"), "w", encoding="utf-8") as f:
            f.write(PLANTS["lan.txt"] + "\n")
        git("add", "b.txt")
        with open(os.path.join(repo, "b.txt"), "w", encoding="utf-8") as f:
            f.write("clean now, but the STAGED copy is not\n")
        if run()[0] != 1:
            fails.append("--staged read the working file, not the staged blob")
        with open(os.path.join(repo, "c.bin"), "wb") as f:
            f.write(NOT_UTF8)
        git("add", "c.bin")
        rc, text = run()
        if rc != 2 or "c.bin (staged) is not UTF-8" not in text:
            fails.append(f"a staged non-UTF-8 blob did not stop --staged with its name: rc={rc} {text.strip()[:100]}")
    finally:
        opsec_sweep.ROOT = saved_root
        os.environ.update(env)
    return fails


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
            fails += not_utf8_case(tmp)
            fails += staged_cases(tmp)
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
    print(f"smoke_opsec_sweep: PASS ({len(PLANTS)} planted values caught, clean folder passed, a non-UTF-8 "
          "file stops it, --staged: fails closed on nothing staged, catches a staged file, the message and "
          "the identity, stops on a staged binary blob)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
