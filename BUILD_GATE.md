# Build Gate — a0-pocket-plugin

This is the project's build gate document. It is a DOCUMENT, not a settings file: every step
below carries its WHY, because a step without a reason gets skipped.

## Per commit

- `python tests/run_all.py` — the unit smokes (`smoke_contract.py`, `smoke_opsec_sweep.py`,
  `smoke_build_zip.py`, `smoke_release_gate.py`) and the opsec sweep over the tracked files. Why: the contract handshake and CONTRACT.md must agree
  with the code, and no personal value may enter a public repo. The maintainer runs the sweep with
  `A0POCKET_SWEEP_TERMS=<a private terms file>` so it also checks the maintainer's own host and
  user names; the file itself never enters the repo. `smoke_opsec_sweep.py` is the sweep's planted
  control: it plants a personal value of each kind, in text and inside binary files (a PNG text chunk,
  a ZIP member), and fails if the sweep misses one. Why: a sweep that finds nothing proves nothing until
  it is shown to catch a plant. `opsec_sweep.py` and `smoke_opsec_sweep.py` are byte-equal to the
  app repo's `tools/` copies; change both repos together.
- Before each `git commit`: `python tests/opsec_sweep.py --staged --message <the message file>`. It
  reads what the commit will record: every staged blob, the message, and the author and committer
  git will write. Why: the tracked-file sweep reads the working files, and a commit records the
  staged ones, its message and an identity. A binary file is read, never skipped: its raw bytes, its
  UTF-16 text, a PNG's text chunks and every member of a ZIP (two levels deep). Why: a skipped file is
  a file nobody checked. A file it still cannot read (a broken ZIP) stops the sweep (exit 2).
- A commit that changes a route, the base handler, setup or hooks ALSO runs the door gate (below).
  Why: a unit test can pass while the route a phone calls is broken.

## The door gate (the plugin at its real door)

```
python scripts/build_zip.py
python3 tests/door/door_gate.py --zip dist/a0_pocket-v<version>.zip --image agent0ai/agent-zero:latest --port 50090
```

It starts a THROWAWAY Agent Zero container (its own empty volume, bound to 127.0.0.1, a random
login), installs the zip through Agent Zero's own Plugin Installer, calls every route as a phone
does, checks install, disable, uninstall and reinstall, prints one PASS or FAIL line per check, and
removes the container. Its last block (`tests/door/route_lines.py`) prints ONE line per route of
CONTRACT.md (`route: <METHOD> <name>`) plus one for the socket; each line makes its own test data
without the plugin's other routes, so a broken handler turns exactly its own line red. A route in
CONTRACT.md with no line, or a line with no route, is a FAIL line too. Run it on any machine with Docker. Why: the plugin is only as good as what
a fresh Agent Zero does with the zip a user downloads. Never point it at an Agent Zero you use.

## Release steps

- Bump `plugin.yaml` `version`. Why: the zip name, the tag and the health answer all read it.
- Write the third-party notice and commit it: `python scripts/third_party_notice.py`. It reads the imports of
  every file the zip ships, writes `THIRD_PARTY_NOTICES.md`, and fails when a shipped file imports a package
  that has no notice line, or a web file loads a script from outside Agent Zero. Why: the zip bundles no
  third-party code today; a new dependency must not ship without its notice.
- Build the zip AFTER the last commit (`python scripts/build_zip.py`). Why: a commit after the build
  means the zip is not the tagged code.
- Run `tests/run_all.py`, then THE RELEASE GATE: `python scripts/release_gate.py` on a machine with
  Docker. It builds the zip and runs the door gate once per image: every Agent Zero version README.md
  names as supported (`SUPPORTED` in the script; `smoke_release_gate.py` keeps the two equal) and
  `agent0ai/agent-zero:latest`, one throwaway container at a time. Two tags with the same digest
  run once. It prints one line per image and per route and exits 0 only when all pass. With no
  private terms file, add `--generic-only` (the zip build's own sweep then checks the generic rules
  only). Why: a thick
  plugin breaks when Agent Zero changes inside, and nothing else would say so before a phone does.
- The release gate's red drill, once per release round: break one handler on purpose (for example
  `ctx.paused = paused` -> `ctx.paused = False` in `api/v1/chat_pause.py`), run
  `python scripts/release_gate.py --image agent0ai/agent-zero:v2.16`, and check that `route: POST chat_pause`
  is the ONLY red route line; then revert. Why: a gate that has never gone red proves nothing.
- Run `python tests/opsec_sweep.py --history` with the private terms file before the FIRST push and
  every push after. Why: a value that reaches a public remote cannot be taken back.
- Tag `v<version>` (== `plugin.yaml` version), cut a GitHub Release with user-facing notes and the
  zip attached, then download the zip back and compare its SHA-256. Why: local state lies about
  release state.

## Machine-readable block

```build-gate
version_files: plugin.yaml
version_pattern: "\d+\.\d+\.\d+"
test_command: "python tests/run_all.py"
artifacts: dist/*.zip
ci_workflow: ""
extra_code_files:
```
