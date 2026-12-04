"""Write THIRD_PARTY_NOTICES.md for the plugin zip, from what the shipped files import.
  python scripts/third_party_notice.py
The zip ships only this repo's own files (scripts/build_zip.py `entries()`), so it bundles no third-party code.
At run time the plugin imports some packages that Agent Zero installs; the notice names them and their licences.
It FAILS (exit 1) when a shipped file imports a module that is not the standard library, this plugin, Agent
Zero's own code or a package listed in PROVIDED below, or when a web file loads a script from anywhere but
Agent Zero or this plugin. A new dependency then needs its notice line before it can ship.
"""
import ast
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_zip import ROOT, entries  # noqa: E402

AGENT_ZERO = {"agent", "api", "helpers", "initialize", "plugins", "python", "usr"}   # plugins: its built-ins (1.1 menu)
PROVIDED = {                      # module: (package, licence as its PyPI page states), installed by Agent Zero
    "crontab": ("crontab", "GNU LGPL v2.1"),
    "flask": ("Flask", "BSD License"),
    "pytz": ("pytz", "MIT"),
    "werkzeug": ("Werkzeug", "BSD-3-Clause"),
}
ANY_SCRIPT = re.compile(r"""(?:import\s.*?from\s*|import\s*\(\s*|src\s*=\s*)["']([^"']+)["']""")


def imports(path: str) -> set[str]:
    tree = ast.parse(open(path, encoding="utf-8").read(), path)
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            out.add(node.module.split(".")[0])
    return out


def main() -> int:
    used, problems = set(), []
    for path, arc in entries():
        if arc.endswith(".py"):
            for mod in imports(path):
                if mod in sys.stdlib_module_names or mod == "__future__" or mod in AGENT_ZERO:
                    continue
                if mod in PROVIDED:
                    used.add(mod)
                else:
                    problems.append(f"{arc}: imports `{mod}`, which has no notice line (PROVIDED)")
        elif arc.endswith((".js", ".html")):
            for src in ANY_SCRIPT.findall(open(path, encoding="utf-8").read()):
                if not src.startswith(("/js/", "/components/", "/plugins/a0_pocket/")):   # Agent Zero's own web paths
                    problems.append(f"{arc}: loads `{src}` from outside Agent Zero and this plugin")
    for p in problems:
        print(f"FAIL {p}")
    if problems:
        return 1
    out = ["# Third-party notices", "",
           "The plugin zip contains only this repository's own files. It bundles no third-party code.", "",
           "The plugin runs inside Agent Zero (MIT License, https://github.com/agent0ai/agent-zero) and uses these "
           "packages that Agent Zero installs. They come with Agent Zero, under their own licences:", "",
           "| Package | Licence |", "|---|---|"]
    out += [f"| {PROVIDED[m][0]} | {PROVIDED[m][1]} |" for m in sorted(used)]
    out += ["", "Its web page uses Agent Zero's own scripts only.", "",
            "Made by `python scripts/third_party_notice.py` from the imports of the files the zip ships."]
    with open(os.path.join(ROOT, "THIRD_PARTY_NOTICES.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    print(f"PASS THIRD_PARTY_NOTICES.md: no bundled third-party code; {len(used)} packages from Agent Zero")
    return 0


if __name__ == "__main__":
    sys.exit(main())
