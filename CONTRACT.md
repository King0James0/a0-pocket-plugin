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
| 405 | `method_not_allowed` | the route does not take this HTTP method |
| 409 | `contract_mismatch` | the header's MAJOR differs from the server's |
| 500 | `server_error` | the server failed; its own log has the details |
| 503 | `plugin_disabled` | the plugin is turned off in Agent Zero |

## Routes

### `GET health`

No key. A discovery route: it answers a caller that sends no contract header.

```json
{"ok": true, "name": "a0 pocket plugin", "version": "0.1.0", "contract": "1.0"}
```
