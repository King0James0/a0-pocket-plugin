# AGENTS.md — operating contract for `a0_pocket`

You are working on an Agent Zero plugin that phones call over the network. A mistake here lets a
stranger drive the user's Agent Zero, leaks a traceback or a secret to a phone, or unpairs every
phone at the next update. Follow these rules exactly. They are not suggestions.

## What this plugin is
- The server side of the A0 Pocket phone app: HTTP routes under `/api/plugins/a0_pocket/v1/`, one
  file per route in `api/v1/`, all built on ONE base handler, `helpers/phone_api.py` `PhoneHandler`.
- `CONTRACT.md` is the one description of every route. The app and the plugin are both tested
  against it. A route change changes `CONTRACT.md` in the same commit.
- Standalone (it does not use Agent Zero's built-in connector plugin). Publishable; removal keeps the
  user's data unless they opt out.

## HARD INVARIANTS — never violate
1. **Every phone route subclasses `phone_api.PhoneHandler`, imported as a MODULE**
   (`from usr.plugins.a0_pocket.helpers import phone_api`). Agent Zero's loader takes the
   `ApiHandler` subclass whose class NAME sorts last in the route file; a class imported by name
   (`PhoneHandler`) can win over yours (`Health`). One route class per file.
2. **The base handler checks, on EVERY call: the HTTP method, the plugin's enabled state, the
   contract header.** Agent Zero checks the method only on a route's first call, and it still serves
   a DISABLED plugin's routes. Never move these checks into a single route.
3. **No traceback text ever reaches a phone.** Every exception becomes the contract's error shape
   (`{"ok": false, "error": {"code", "message"}}`); the detail goes to Agent Zero's own log only.
4. **No route path parameters.** Agent Zero maps one URL to one file; every id goes in the query
   string or the JSON body.
5. **User data lives OUTSIDE the plugin folder, in `usr/a0_pocket/` (`setup.data_dir()`).** Removal
   keeps it unless `delete_data_on_uninstall` is true. The user's update path is remove, then install;
   data inside the plugin folder would unpair every phone at every update.
6. **Setup never raises.** `setup.ensure()` and `setup.cleanup()` log and return.
7. **Never edit Agent Zero's own files, and never patch its route table.** A thing only a core edit
   can give is a finding for the maintainer, not a workaround.
8. **No personal value in this repo:** no address, host name, user name, path on a developer's
   machine, key or session id, in code, tests, fixtures or docs. `tests/opsec_sweep.py` runs on every
   commit.
9. **Resource hygiene:** no event loop created per call, every queue bounded, every external call
   capped in time, every live stream detects a dead client.
10. **A phone proves itself with its key only** (`X-A0Pocket-Key: <device_id>.<key>`, checked in
    `PhoneHandler` before the contract). Only `health` and `pair` set `requires_key = False`. A web
    login cookie never counts on a phone route, and no answer depends on the caller's address or an
    `X-Forwarded-For` header. The store keeps only the key's SHA-256.
11. **The pairing page's handler (`api/admin/pairing.py`) is a plain `ApiHandler` with Agent Zero's
    login and CSRF checks ON, and it never imports `phone_api`** (the loader could pick
    `PhoneHandler`, which turns both checks off). Never import one route file from another.
12. **All state that must last is in `helpers/store.py` (`pocket.db`).** A write that reads first
    runs in `store.connect(write=True)` (`BEGIN IMMEDIATE`); an exception inside that block rolls the
    write back, so record a failure first and raise after the block.

## Build discipline
- **Per change:** `python tests/run_all.py` (the unit smokes and the opsec sweep, no Agent Zero
  needed). A route change also runs the door gate against a THROWAWAY Agent Zero container
  (`BUILD_GATE.md` names the command). Bump `plugin.yaml` `version` for every shippable change.
- **Push == Release.** A push without a tagged GitHub Release looks like nothing shipped. Tag ==
  `plugin.yaml` version; attach the installable zip; opsec-clean notes; no AI attribution lines.
- **Keep THIS file current** when an invariant, a cited path or seam, or what the plugin is changes.
- **Test in a THROWAWAY container only**, installed from the built zip through Agent Zero's Plugin
  Installer. Never on a user's own Agent Zero.
- **Commits:** one human author with a GitHub no-reply address; no co-author or AI trailers.

## Knowledge map
- **Routes and answers:** `CONTRACT.md`.
- **Gates and commands:** `BUILD_GATE.md`.
- **User docs:** `README.md`.

## Verified Agent Zero mechanics (2.16; re-check on every Agent Zero update)
- A plugin's `api/<sub>/<name>.py` is served at `/api/plugins/<plugin>/<sub>/<name>`; GET and DELETE
  must be listed in `get_methods()` (default POST only).
- `ApiHandler.handle_request` turns an exception into a 500 with the error TEXT; `PhoneHandler`
  overrides it for that reason.
- `requires_auth` lets every caller through when Agent Zero has no login set (the pairing page then
  shows a warning). `csrf_protect` accepts the `X-CSRF-Token` header OR the `csrf_token_<runtime>`
  cookie. `/api/csrf_token` gives a token with no login set only to an allowed Origin.
- The dispatch caches the wrapped handler per path and skips the method check after the first call.
- `plugins.get_toggle_state(name)` gives `"enabled"` / `"disabled"`; the route dispatch never reads it.
- `plugins.get_plugin_config(name)` returns the saved `config.json` OR the defaults, never merged.
- Uninstall runs `hooks.uninstall()` and then deletes `usr/plugins/<name>/` and the plugin's
  project- and agent-level config folders; it does not touch `usr/a0_pocket/` (the door gate proves
  the data folder stays).
- After ANY user plugin's Python changes (an install or update of any plugin), Agent Zero purges
  the whole `usr.plugins` module namespace and every API handler cache. So state kept in a helper
  module's memory (counters, caches) can reset at any time: anything that must last (keys, pairing
  codes, rate-limit state) lives on disk under `usr/a0_pocket/`.
- Agent Zero itself answers, before the plugin runs, with `text/plain` in two cases: an unknown
  route (404) and the FIRST call of a route with a method it does not list (405).
