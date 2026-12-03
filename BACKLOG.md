# Backlog — a0-pocket-plugin

Each entry: what, and the bar that makes it done. A built entry is stamped at its FRONT.

- **BUILT 2026-12-03, commit e68b580.** **P1 — the plugin skeleton.** The server side is an
  Agent Zero plugin installed from a zip through the Plugin Installer, with no file written outside
  its own folder and its data folder. Bar: install, disable, uninstall and reinstall pass in a
  throwaway container; user data survives an uninstall unless the delete-data setting is on.
- **BUILT 2026-12-03, commit e68b580.** **P5 — the version handshake.** CONTRACT.md carries the
  contract version; every route refuses a different MAJOR with one sentence that names both
  versions and what to update. Bar: an older and a newer MAJOR each get the sentence; the same
  MAJOR works.
- **BUILT 2026-12-03, commit 172f285.** **P3 — one key and one device ID per phone, and pairing.**
  Bar: CONTRACT.md "pairing" and the door gate's pairing checks, both directions. Its last part,
  a removed key's open live stream ends, was built with P2a in commit f8945c7.
- **BUILT 2026-12-03, commit f8945c7.** **P2a — the chat routes and live events.** Bar: every chat
  route answers at the door as CONTRACT.md says; live events reach only the phone they belong to.
- **P2b — tasks, files, health details.** Bar: task routes match Agent Zero's scheduler; a file
  path outside the allowed folders is refused.
- **P4 — the what-is-new list.** Bar: a reply or a scheduled result that ends while the app is
  closed is in the list at the next open; one phone never sees another phone's rows.
- **P6 — the release gate on the newest Agent Zero.** Bar: one command, one PASS or FAIL line per
  route, for each supported Agent Zero version and `latest`.
- **P7 — the gate document and the opsec sweep.** Bar: BUILD_GATE.md names the per-commit suite
  and the release gate; the sweep catches its planted control.
