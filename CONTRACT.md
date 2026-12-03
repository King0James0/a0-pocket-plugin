# A0 Pocket phone contract

Contract version: 1.0

This file is the one description of what the A0 Pocket app may call on the A0 Pocket plugin. The
plugin and every app (Android now, others later) are tested against it. A change to a route changes
this file in the same commit.

## Versions

- The contract version is `MAJOR.MINOR`. A new MINOR only adds (a new route, a new optional field).
  A new MAJOR may remove or change something.
- The app sends its contract version on every call in the header `X-A0Pocket-Contract: 1.0`.
- A call whose MAJOR differs from the server's is refused with status `409` and the code
  `contract_mismatch`. The message names both contract versions, the plugin version, and what to
  update (the app or the plugin).
- A call with no header is refused with `400` `contract_missing`, except on a discovery route
  (`health`). A header that is not `MAJOR.MINOR` is refused with `400` `contract_invalid`.

## The key

- A phone gets ONE device ID and ONE key when it pairs (`POST pair`). The server keeps only the
  key's SHA-256; a lost key cannot be read back, only replaced by pairing again.
- Every route except `health` and `pair` needs the header
  `X-A0Pocket-Key: <device_id>.<key>`. A web login cookie never counts on a phone route.
- 10 wrong keys for one device ID in a minute make that ID wait (`429`, with `retry_after` in
  seconds and a `Retry-After` header); the right key is refused during the wait too. Wrong keys for
  IDs the server does not know (also a removed phone's ID) share one count, so such a call can get
  `429` before `401`. 10 wrong pairing codes in a minute, from anybody, make every pairing wait
  the same way, for as long as the wrong codes go on.
- The key header and the `health` route keep their shape in every MAJOR, so an app can always
  learn which contract a server speaks.
- No answer depends on the caller's address.

## Pairing

The A0 Pocket page in Agent Zero's web UI (Plugins list, A0 Pocket, Open; it needs the Agent Zero
login) makes a one-time code. A code works ONE time and ends after 10 minutes. The page shows it as
text (`ABCD-EFGH`) and, for an `https://` address, as a QR code that holds this JSON:

```json
{"a0pocket": 1, "url": "https://host:port", "code": "ABCD-EFGH"}
```

- `a0pocket` is the QR format version; an app refuses another number.
- `url` is the address the page shows in its editable field: by default the scheme, host and port
  of the page itself. The app calls `<url>/api/plugins/a0_pocket/v1/...`.
- A code typed by hand may use lower case, and `O`, `I` and `L` read as `0`, `1` and `1`.

The page lists the paired phones (ID, name, app version, contract version, last seen, calls and
errors in the last day) and removes one or all of them. That page's own handler is not part of this
contract.

## Address

Every route is `<server>/api/plugins/a0_pocket/v1/<name>`. A route has no path parameter: every id
goes in the query string (GET) or in the JSON body (POST).

## Answers

- Success: status `200` and a JSON object with `"ok": true`.
- Error: a JSON object, never a traceback:

```json
{"ok": false, "error": {"code": "<code>", "message": "<one plain sentence>"}}
```

  `error` may carry more fields (for example the versions on a contract error).

- Two answers come from Agent Zero itself, before the plugin runs, as `text/plain` (an app treats
  any non-JSON answer by its status): `404` for a route that does not exist (for example an older
  plugin that lacks a newer route), and `405` for the FIRST call of a route with a method it does
  not take. Neither holds a traceback.

Codes every route can answer:

| Status | Code | When |
|---|---|---|
| 400 | `contract_missing` | no `X-A0Pocket-Contract` header (not on `health`) |
| 400 | `contract_invalid` | the header is not `MAJOR.MINOR` |
| 401 | `key_missing` | no `X-A0Pocket-Key` header on a keyed route |
| 401 | `key_invalid` | the key is wrong, removed or never paired; `error.device_id` names the ID it claimed |
| 405 | `method_not_allowed` | the route does not take this HTTP method |
| 409 | `contract_mismatch` | the header's MAJOR differs from the server's |
| 413 | `body_too_large` | the body is over the route's limit (64 KB; `pair` 4 KB) |
| 429 | `too_many_attempts` | too many wrong keys or codes; wait `error.retry_after` seconds |
| 500 | `server_error` | the server failed; its own log has the details |
| 503 | `plugin_disabled` | the plugin is turned off in Agent Zero |

On a keyed route the key is checked before the contract version, so a paired phone's contract
error carries `error.device_id` too. Every refused or failed call writes one line to Agent Zero's
log that names the device ID (or the ID a wrong key claimed).

## Routes

### `GET health`

No key. A discovery route: it answers a caller that sends no contract header.

```json
{"ok": true, "name": "a0 pocket plugin", "version": "0.1.0", "contract": "1.0"}
```

### `POST pair`

No key. Trades a one-time code for a device ID and a key.

In: `{"code": "ABCD-EFGH", "device_name": "Pixel 8", "app_version": "0.1.0"}` (`device_name` is cut
to 60 characters).

```json
{"ok": true, "device_id": "ph-3fa9c1d2e4b5a697", "key": "<43 characters>",
 "server": {"plugin": "0.1.0", "contract": "1.0"}}
```

Errors: `400` `bad_request` (no code or no name), `401` `code_invalid` (wrong, used or older than 10
minutes: one code for all three), `429` `too_many_attempts`.

### `GET session`

Keyed. Who this phone is, and the server's versions.

```json
{"ok": true, "device_id": "ph-3fa9c1d2e4b5a697", "name": "Pixel 8", "plugin": "0.1.0", "contract": "1.0",
 "agent_zero": "v2.16"}
```

### `POST unpair`

Keyed. This phone forgets the server: its device ID and key are removed. It removes the CALLER only;
a device ID in the body is ignored.

```json
{"ok": true, "device_id": "ph-3fa9c1d2e4b5a697"}
```
