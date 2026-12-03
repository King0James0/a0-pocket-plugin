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
| 413 | `body_too_large` | the body is over the route's limit (64 KB; `pair` 4 KB; `attachment_upload` 25 MB) |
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

### Chats: the rules for every chat route

- The phone sees every **user** chat of Agent Zero (the web UI's list), also chats made in the web UI.
  It never sees a scheduled-task or background chat; such an ID answers `404` `chat_not_found`.
  It also never sees a chat whose ID is not one plain name (letters, digits, `_`, `-`, at most 64):
  Agent Zero's own IDs always are, but its `chat_create` accepts any string, and a chat ID becomes a
  folder name on the server. Such an ID answers `404` `chat_not_found` on every route.
- **A read never creates a chat.** Only `chat_create` and a `chat_send` with no `context_id` make one.
  Any other route, and the socket's `subscribe`, answers `404` `chat_not_found` for an unknown ID.
- A message's text comes from Agent Zero's chat log. Agent Zero cuts a reply over 250,000 characters
  and any other item over 15,000 characters in the middle; the phone shows the text as Agent Zero
  keeps it.
- The reply to a send comes over the socket, not in the send's answer.

More codes of the chat routes:

| Status | Code | When |
|---|---|---|
| 400 | `bad_request` | a field is missing or has the wrong type |
| 400 | `bad_attachment` | a `chat_send` attachment name is not a file of this chat |
| 403 | `path_forbidden` | a name is outside the chat's attachment folder |
| 404 | `chat_not_found` | no user chat has this `context_id` (a read never creates one) |
| 404 | `not_found` | the attachment name is not (or no longer) in the chat's folder |
| 409 | `model_not_configured` | Agent Zero has no chat model set; the message was not sent |
| 411 | `length_required` | an upload without a `Content-Length` (chunked or empty) |

### `GET chats_list`

Keyed. `{"ok": true, "chats": [Chat, ...]}`, newest first. A `Chat`:

```json
{"id": "Ab3dE5gH", "name": "", "created_at": "...", "last_message": "...", "running": false,
 "paused": false, "log_guid": "...", "log_version": 12, "made_by_phone": true}
```

### `POST chat_create`

Keyed. In: `{}`. Out: `{"ok": true, "chat": Chat}`.

### `POST chat_delete`

Keyed. In: `{"context_id": "..."}`. Out: `{"ok": true, "context_id": "..."}`. It stops the chat, removes it,
its scheduled tasks and its attachments. Any paired phone may delete any listed chat.

### `GET chat_history`

Keyed. In: `?context_id=...&limit=50&before_no=` (`limit` 1-200; `before_no` for older pages).

```json
{"ok": true, "context_id": "...", "messages": [Message, ...], "log_guid": "...", "log_version": 31,
 "running": false, "paused": false}
```

A `Message`: `{"no": 4, "id": "...", "role": "user" | "assistant", "content": "...", "timestamp": 1764790000.5,
"final": true, "attachments": ["3fa9c1d2e4b5_photo.jpg"]}` (`timestamp` in seconds). Pass `log_guid` and
`log_version` to the socket's `subscribe` so nothing is lost or doubled between the history and the live events.

### `POST chat_send`

Keyed. In: `{"context_id": "..." (optional), "text": "...", "attachments": ["<name from attachment_upload>"]}`.
Out: `{"ok": true, "context_id": "...", "message_id": "...", "intervened": false, "created": false}`.

- Attachments need a `context_id` (an upload needs a chat): with attachments and no `context_id`
  the send is `400` `bad_request` and no chat is made.
- No `context_id`: a new chat is made (`created: true`). If the send is then refused with `409`
  `model_not_configured`, that new chat is removed again, so a refused send leaves no empty chat.
- A send to a chat that is running joins the running turn (`intervened: true`), as in Agent Zero's web UI.
  The app keeps its own queue and sends when the chat is idle if it wants a new turn.
- A send unpauses a paused chat.
- Errors: `400` `bad_request`, `400` `bad_attachment`, `404` `chat_not_found`, `409` `model_not_configured`.

### `POST chat_intervene`

Keyed. As `chat_send`, but `context_id` is required and no chat is made.

### `POST chat_pause`

Keyed. In: `{"context_id": "...", "paused": true | false}`. Out: `{"ok": true, "context_id": "...", "paused": true}`.

### `POST chat_stop`

Keyed. In: `{"context_id": "..."}`. Out: `{"ok": true, "context_id": "...", "stopped": true}` (`stopped` is
false when nothing was running). Agent Zero adds the line "Agent process stopped." to the chat.

### `POST attachment_upload`

Keyed. In: `?context_id=...&filename=photo.jpg`; the body is the file's bytes
(`Content-Type: application/octet-stream`) with a `Content-Length`, at most 25 MB. Out:
`{"ok": true, "context_id": "...", "name": "3fa9c1d2e4b5_photo.jpg", "size": 12345, "sha256": "..."}`.
Send `name` in `chat_send`'s `attachments`. Over 25 MB: `413` `body_too_large`. No `Content-Length`
(a chunked body) or an empty file: `411` `length_required`. A body that ends before its
`Content-Length`: `400` `bad_request` (if the phone still listens). A refused upload keeps nothing.

### `GET attachment_get`

Keyed. In: `?context_id=...&name=...`. Out: the file. Images, audio, video, PDF and plain text come with
their type; anything else (also HTML and SVG) as `application/octet-stream`, always with
`X-Content-Type-Options: nosniff`. A name outside the chat's folder: `403` `path_forbidden`. A missing
file: `404` `not_found`.

### The live socket (`/ws`)

Connect Socket.IO to `<server>/ws` (namespace `/ws`) with `auth = {"handlers": ["plugins/a0_pocket/v1/ws"]}`
and an `Origin` header equal to the address the phone dialled. Then, within 10 seconds:

1. `hello` `{"key": "<device_id>.<key>", "contract": "1.0"}` -> ack data `{"ok": true, "device_id": "...", "contract": "1.0"}`.
2. `subscribe` `{"context_id": "...", "log_guid": "...", "from_version": 31}` -> `{"ok": true, "context_id": "..."}`.
   Without `from_version` the socket sends only what happens from now on. One subscription per
   socket; a new `subscribe` replaces it. `unsubscribe` `{}` ends it.

A socket with no valid key gets **no event** and is closed: no `hello` in 10 s, a wrong or removed key,
a wrong contract MAJOR, the plugin turned off, or a 4th socket of one phone (at most 3). The app calls
`GET session` to learn why. A removed phone's subscribed socket closes within 5 seconds, and it can
start no new subscription. Unknown event names are ignored.

The server sends one event name, `a0pocket`; its envelope's `data` is one of:

| `type` | Fields | When |
|---|---|---|
| `delta` | `context_id, message_id, no, replace, text` | the reply grows: `text` is the new part; `replace: true` means "this is the whole text so far" |
| `message` | `context_id` + a `Message` | a user message, or a reply that is final |
| `activity` | `context_id, no, kind, heading` | the agent uses a tool (`kind`: tool, code_exe, browser, mcp, subagent) |
| `state` | `context_id, running, paused, log_guid, log_version` | running or paused changed |
| `reset` | `context_id, log_guid` | the chat was reset: drop what you have and read the history again |
| `chat_gone` | `context_id` | the chat was deleted; the subscription ends |

The events of one reply arrive in order. A `message` with a `no` the app already holds replaces
that message. After a new `subscribe`, one late event of the old chat can still arrive: the app
drops every event whose `context_id` is not the chat it subscribed to last. The app may send
`subscribe` right after `hello`, without waiting for the hello's answer. A phone may also receive Agent Zero's own events on the
shared namespace; it ignores every event name but `a0pocket`.
