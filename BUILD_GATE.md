# Build Gate — a0-pocket-plugin

This is the project's build gate document. It is a DOCUMENT, not a settings file: every step
below carries its WHY, because a step without a reason gets skipped.

## Per commit

- `python tests/run_all.py` — the unit smokes (`smoke_contract.py`, `smoke_opsec_sweep.py`) and
  the opsec sweep over the tracked files. Why: the contract handshake and CONTRACT.md must agree
  with the code, and no personal value may enter a public repo. The maintainer runs the sweep with
  `A0POCKET_SWEEP_TERMS=<a private terms file>` so it also checks the maintainer's own host and
  user names; the file itself never enters the repo.
- A commit that changes a route, the base handler, setup or hooks ALSO runs the door gate (below).
  Why: a unit test can pass while the route a phone calls is broken.

## The door gate (the plugin at its real door)

```
python tools/build_zip.py
python3 tests/door/door_gate.py --zip dist/a0_pocket-v<version>.zip --image agent0ai/agent-zero:latest --port 50090
```

It starts a THROWAWAY Agent Zero container (its own empty volume, bound to 127.0.0.1, a random
login), installs the zip through Agent Zero's own Plugin Installer, calls every route as a phone
does, checks install, disable, uninstall and reinstall, prints one PASS or FAIL line per check, and
removes the container. Run it on any machine with Docker. Why: the plugin is only as good as what
a fresh Agent Zero does with the zip a user downloads. Never point it at an Agent Zero you use.

## Release steps

- Bump `plugin.yaml` `version`. Why: the zip name, the tag and the health answer all read it.
- Build the zip AFTER the last commit (`python tools/build_zip.py`). Why: a commit after the build
  means the zip is not the tagged code.
- Run `tests/run_all.py`, then the door gate on `agent0ai/agent-zero:latest` and on every Agent Zero
  version README.md names as supported. Why: a thick plugin breaks when Agent Zero changes inside.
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
