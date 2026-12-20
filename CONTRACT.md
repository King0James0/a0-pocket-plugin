# A0 Pocket phone contract

Contract version: 1.2

This file is the one description of what the A0 Pocket app may call on the A0 Pocket plugin. The
plugin and every app (Android now, others later) are tested against it. A change to a route changes
this file in the same commit.

## Versions

- The contract version is `MAJOR.MINOR`. A new MINOR only adds (a new route, a new optional field).
  A new MAJOR may remove or change something.
- The app sends its contract version on every call in the header `X-A0Pocket-Contract: 1.2`.
- 1.1 (plugin 0.2.0) adds to 1.0; an app that sends 1.0 keeps working. What 1.1 adds is marked
  "(1.1)" where it is described.
- 1.2 (plugin 0.3.0) adds Agent Zero's projects to 1.1; an app that sends 1.1 or 1.0 keeps working.
  What 1.2 adds is marked "(1.2)" where it is described.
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
{"a0pocket": 1, "url": "https://agent-zero.example:8443", "code": "ABCD-EFGH"}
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
| 413 | `body_too_large` | the body is over the route's limit (64 KB; `pair` 4 KB; `attachment_upload` 500 MB) |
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
{"ok": true, "name": "a0 pocket plugin", "version": "0.3.0", "contract": "1.2"}
```

### `POST pair`

No key. Trades a one-time code for a device ID and a key.

In: `{"code": "ABCD-EFGH", "device_name": "Pixel 8", "app_version": "0.1.0"}` (`device_name` is cut
to 60 characters).

```json
{"ok": true, "device_id": "ph-947d1cb1df1e923c", "key": "<43 characters>",
 "server": {"plugin": "0.3.0", "contract": "1.2"}}
```

Errors: `400` `bad_request` (no code or no name), `401` `code_invalid` (wrong, used or older than 10
minutes: one code for all three), `429` `too_many_attempts`.

### `GET session`

Keyed. Who this phone is, and the server's versions.

```json
{"ok": true, "device_id": "ph-947d1cb1df1e923c", "name": "phone A", "plugin": "0.3.0", "contract": "1.2",
 "agent_zero": "v2.16"}
```

### `POST unpair`

Keyed. This phone forgets the server: its device ID and key are removed. It removes the CALLER only;
a device ID in the body is ignored.

```json
{"ok": true, "device_id": "ph-947d1cb1df1e923c"}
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
| 404 | `project_not_found` | (1.2) no Agent Zero project has this name |
| 409 | `model_not_configured` | Agent Zero has no chat model set; the message was not sent |
| 411 | `length_required` | an upload without a `Content-Length` (chunked or empty) |

### `GET chats_list`

Keyed. Every listed chat, newest first; each item of `chats` is a `Chat`:

```json
{"ok": true, "chats": [{"id": "jxClhDed", "name": "", "created_at": "2026-12-03T14:58:02.415000+01:00",
 "last_message": "2026-12-03T14:58:40.120000+01:00", "running": false, "paused": false,
 "log_guid": "bfc3a82f-dfbb-4337-bfe2-0e818bd2eacb", "log_version": 29, "made_by_phone": true,
 "pinned": false, "archived": false, "project": {"name": "garden", "title": "Garden", "color": "#06d6a0"}}]}
```

`created_at` and `last_message` are ISO 8601 times with the offset of Agent Zero's time zone; a chat
with no message yet has the time 0 (1970-01-01). `name` is `""` until Agent Zero names the chat.
(1.1) `pinned` is Agent Zero's pin (`false` when its `_pin_to_top` is off) and `archived` A0 Pocket's
own mark (the chat menu, below); only `chats_list` carries them, the other answers with a `Chat` do not.
The order stays newest first; the app puts pinned chats on top and archived ones in its Archived list.
(1.2) `project` is the chat's Agent Zero project as the web page shows it (`name`, `title`, `color`;
`color` may be `""`), or `null` for a chat in no project. It is sent also when the project folders are
unavailable (see Projects below). Only `chats_list` carries it.

### `POST chat_create`

Keyed. In: `{}`, or (1.2) `{"project": "<name>"}` to start the chat in that Agent Zero project, as the
web page's "New chat" in a project folder does. An unknown project is `404` `project_not_found` and
makes no chat.

```json
{"ok": true, "chat": {"id": "jxClhDed", "name": "", "created_at": "2026-12-03T14:58:02.415000+01:00",
 "last_message": "2026-12-03T14:58:02.415000+01:00", "running": false, "paused": false,
 "log_guid": "bfc3a82f-dfbb-4337-bfe2-0e818bd2eacb", "log_version": 0, "made_by_phone": true}}
```

### `POST chat_delete`

Keyed. In: `{"context_id": "..."}`. It stops the chat, removes it, its scheduled tasks and its
attachments.

```json
{"ok": true, "context_id": "jxClhDed"}
```
 Any paired phone may delete any listed chat.

### `GET chat_history`

Keyed. In: `?context_id=...&limit=50&before_no=` (`limit` 1-200; `before_no` for older pages).

```json
{"ok": true, "context_id": "jxClhDed", "messages": [
  {"no": 0, "id": "5b0e8c1a-34f2-4d7e-a1c9-0f6e2b9d8a71", "role": "user", "content": "What is on today?",
   "timestamp": 1764770282.41, "final": true, "attachments": ["3fa9c1d2e4b5_photo.jpg"]},
  {"no": 3, "id": "e2a7c9d4-1b6f-4a83-9e05-7c4d2f8b1a36", "role": "assistant", "content": "Two meetings.",
   "timestamp": 1764770290.87, "final": true, "attachments": []}],
 "log_guid": "bfc3a82f-dfbb-4337-bfe2-0e818bd2eacb", "log_version": 31, "running": false, "paused": false}
```

A `Message`: `{"no": 4, "id": "...", "role": "user" | "assistant", "content": "...", "timestamp": 1764790000.5,
"final": true, "attachments": ["3fa9c1d2e4b5_photo.jpg"]}` (`timestamp` in seconds). Pass `log_guid` and
`log_version` to the socket's `subscribe` so nothing is lost or doubled between the history and the live events.

### `POST chat_send`

Keyed. In: `{"context_id": "..." (optional), "text": "...", "attachments": ["<name from attachment_upload>"]}`.
Out:

```json
{"ok": true, "context_id": "jxClhDed", "message_id": "bea5d95f-b9b3-4725-8269-8fc7261f5b68",
 "intervened": false, "created": true}
```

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

```json
{"ok": true, "context_id": "jxClhDed", "message_id": "bea5d95f-b9b3-4725-8269-8fc7261f5b68",
 "intervened": true, "created": false}
```

### `POST chat_pause`

Keyed. In: `{"context_id": "...", "paused": true | false}`.

```json
{"ok": true, "context_id": "jxClhDed", "paused": true}
```

### `POST chat_stop`

Keyed. In: `{"context_id": "..."}`. `stopped` is false when nothing was running.

```json
{"ok": true, "context_id": "jxClhDed", "stopped": true}
```
 Agent Zero adds the line "Agent process stopped." to the chat.

### The chat menu (1.1): the rules for `chat_info`, `chat_update` and `chat_compact`

- Each change runs through Agent Zero's OWN route for it, in the server's process: rename through the
  built-in plugin `_chat_naming`, pin through `_pin_to_top`, the agent profile through Agent Zero's
  `agent_profile_set`, the model preset through `_model_config`, compaction through `_chat_compaction`.
  So the web page shows the same result, and Agent Zero's rules and sentences apply.
- Archive is A0 Pocket's own list: an archived chat stays in Agent Zero and in the web page; only the
  app moves it to its Archived list. Deleting the chat removes the mark.
- A built-in plugin that is turned off or missing makes its feature unavailable: `chat_info` names it
  in `unavailable` (feature -> one sentence that names the plugin), and a call that needs it is `409`
  `feature_unavailable` with that sentence and `error.feature`. The features: `rename`, `pin`,
  `compact`, `model_preset`, `context` (the gauge), and (1.2) `folders` (the project folders, Agent
  Zero's built-in plugin `_sidebar_folders`; see Projects below).
- A change Agent Zero refuses is its status (400, 403, 404 or 409) with the code
  `agent_zero_refused` and Agent Zero's own sentence as the message.

### `GET chat_info`

Keyed. In: `?context_id=...`. Read from Agent Zero at each call, never stored: `tokens` is how much of
the context window the chat uses now (Agent Zero's own count, as its gauge shows it) and
`context_window` the chat model's context length in Agent Zero's settings (both `null` when `context`
is unavailable). `agent_profiles` are the profiles this chat may use (`name` to send, `label` to show).
`model_preset` is `null` when `model_preset` is unavailable; `effective` is the preset the chat uses,
`chosen_here` says it was picked for this chat (not the default), `allowed` is Agent Zero's per-chat
override setting, `names` the presets to pick from.

```json
{"ok": true, "context_id": "jxClhDed", "name": "Morning plan", "pinned": false, "archived": false,
 "running": false, "tokens": 18342, "context_window": 128000, "unavailable": {},
 "agent_profile": "agent0", "agent_profiles": [{"name": "agent0", "label": "Agent 0"},
 {"name": "researcher", "label": "Researcher"}],
 "model_preset": {"effective": "Default", "chosen_here": false, "allowed": true, "names": ["Default", "Fast"]}}
```

### `POST chat_update`

Keyed. In: `{"context_id": "...", ...}` with EXACTLY ONE of `"name": "..."` (1-200 characters),
`"pinned": true|false`, `"archived": true|false`, `"agent_profile": "<name>"` or
`"model_preset": "<name>"` (`null` goes back to the default preset). Out: `chat_info`'s answer after
the change. More or none of them: `400` `bad_request`. Pinning a pinned chat (or unpinning an unpinned
one) changes nothing and is `200`.

```json
{"ok": true, "context_id": "jxClhDed", "name": "Morning plan", "pinned": true, "archived": false,
 "running": false, "tokens": 18342, "context_window": 128000, "unavailable": {},
 "agent_profile": "agent0", "agent_profiles": [{"name": "agent0", "label": "Agent 0"}],
 "model_preset": {"effective": "Default", "chosen_here": false, "allowed": true, "names": ["Default"]}}
```

### `POST chat_compact`

Keyed. In: `{"context_id": "...", "action": "stats"}` for the confirm step, then `"action": "compact"`.
`stats` answers the numbers Agent Zero's own confirm step shows; `compact` starts Agent Zero's
compaction (the chat runs while it works; `chat_info.running` and the socket's `state` say when it
ends) and answers `"started": true`.

```json
{"ok": true, "stats": {"message_count": 14, "token_count": 18342, "model_name": "Default"}, "started": false}
```

Refusals: a running chat or a chat with one message is Agent Zero's `agent_zero_refused` (409 or 400);
under Agent Zero's minimum (1,000 tokens) is `409` `too_small` with Agent Zero's sentence; another
`action` is `400` `bad_request`.

### Projects (1.2): the rules for `projects_list` and `project_create`

- The projects are Agent Zero's own: a project made on the phone shows in Agent Zero's projects list
  and as a folder in its web page, and a project made in the web page shows on the phone. Each call runs
  Agent Zero's own project code in the server's process.
- The web page shows projects as folders through Agent Zero's built-in plugin `_sidebar_folders`. When
  it is turned off or missing, the phone's folders are unavailable too: `projects_list` and
  `project_create` answer `409` `feature_unavailable` with the sentence that names it (`error.feature`
  is `folders`), and `chat_info` names `folders` in `unavailable`. The app then shows its plain chat
  list and that sentence. `chats_list` still sends each chat's `project`, and `chat_create` still
  starts a chat in a project: both are Agent Zero's core.
- A project's `name` is its folder name on the server and never changes; `title` is what a person
  reads. `color` is `""` or a colour `#rrggbb` (Agent Zero's own colours may also be `#rrggbbaa`).

### `GET projects_list`

Keyed. Every Agent Zero project, by `name`:

```json
{"ok": true, "projects": [{"name": "garden", "title": "Garden", "description": "Beds and watering",
 "color": "#06d6a0"}]}
```

### `POST project_create`

Keyed. In: `{"title": "Garden", "description": "Beds and watering", "color": "#06d6a0"}`. `title` is 1-200
characters; `description` (at most 2,000 characters) and `color` may be left out. The `name` is made from
the title by the web page's own rule (lower case, other signs as `_`); when a project already has it,
`_2`, `_3`, ... is added, so an older project is never changed. A bad field is `400` `bad_request`; a
refusal of Agent Zero's is `400` `agent_zero_refused` with its sentence.

```json
{"ok": true, "project": {"name": "garden", "title": "Garden", "description": "Beds and watering",
 "color": "#06d6a0"}}
```

### `POST attachment_upload`

Keyed. In: `?context_id=...&filename=photo.jpg`; the body is the file's bytes
(`Content-Type: application/octet-stream`) with a `Content-Length`, at most 500 MB (since plugin 0.1.1; 25 MB before).

```json
{"ok": true, "context_id": "jxClhDed", "name": "3fa9c1d2e4b5_photo.jpg", "size": 12345,
 "sha256": "5f70bf18a086007016e948b04aed3b82103a36bea41755b6cddfaf10ace3c6ef"}
```

Send `name` in `chat_send`'s `attachments`. Over 500 MB: `413` `body_too_large`. No `Content-Length`
(a chunked body) or an empty file: `411` `length_required`. A body that ends before its
`Content-Length`: `400` `bad_request` (if the phone still listens). A refused upload keeps nothing.

### `GET attachment_get`

Keyed. In: `?context_id=...&name=...`. Out: the file. Images, audio, video, PDF and plain text come with
their type; anything else (also HTML and SVG) as `application/octet-stream`, always with
`X-Content-Type-Options: nosniff`. A name outside the chat's folder: `403` `path_forbidden`. A missing
file: `404` `not_found`. A `Range: bytes=<first>-<last>` header gets `206` with only those bytes (the app
reads the start of a video this way for its first frame); without one the whole file comes with `200`.

### Tasks: the rules for every task route

- The tasks are Agent Zero's own scheduler tasks: a task made on the phone shows in Agent Zero's task
  list, and a task made in the web UI shows on the phone.
- A task made on the phone runs in the phone's time zone (`client_info`); without one, in Agent Zero's.
  Agent Zero's own time zone is never changed by a phone.
- A task's own chat is not in `chats_list`; its results come in the what-is-new list.

A `Task`:

```json
{"uuid": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43", "name": "Morning news", "state": "idle", "plugin_name": null, "attachments": [], "project_name": null, "project_color": null,
 "created_at": "2026-12-03T09:00:12.004000+01:00", "updated_at": "2026-12-03T09:00:12.004000+01:00",
 "last_run": null, "next_run": "2026-12-04T08:00:00+01:00", "context_id": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43",
 "dedicated_context": true, "project": {"name": null, "color": null}, "type": "scheduled",
 "schedule": {"minute": "0", "hour": "8", "day": "*", "month": "*", "weekday": "*", "timezone": "Europe/Prague"},
 "schedule_anchor": null, "last_result_preview": "", "last_result_truncated": false, "read_only": false}
```
`state` is `idle`, `running`, `disabled` or `error`. `type` may also be `adhoc` or `planned` (made in the
web UI); those have no `schedule` and no `schedule_anchor`, and a `planned` task has a `plan` instead.
The times are ISO 8601 with the offset of Agent Zero's time zone, or `null`. `project` repeats
`project_name` and `project_color` (Agent Zero's own shape). An app ignores fields it does not know. A `read_only` task belongs to another plugin.

More codes of the task, file and what-is-new routes:

| Status | Code | When |
|---|---|---|
| 400 | `bad_schedule` | a task's schedule is not a valid cron schedule |
| 400 | `bad_timezone` | the time zone is not a known IANA name such as `Europe/Prague` |
| 404 | `task_not_found` | no task of Agent Zero's scheduler has this `task_id` |
| 409 | `task_busy` | the task is running now |
| 409 | `task_disabled` | the task is turned off; turn it on first |
| 413 | `file_too_large` | the file is larger than the most this route sends (500 MB; 100 MB before plugin 0.1.1) |

### `GET tasks_list`
Keyed. Each item of `tasks` is a `Task`.

```json
{"ok": true, "tasks": [{"uuid": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43", "name": "Morning news", "state": "idle", "plugin_name": null, "attachments": [], "project_name": null, "project_color": null,
 "created_at": "2026-12-03T09:00:12.004000+01:00", "updated_at": "2026-12-03T09:00:12.004000+01:00",
 "last_run": null, "next_run": "2026-12-04T08:00:00+01:00", "context_id": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43",
 "dedicated_context": true, "project": {"name": null, "color": null}, "type": "scheduled",
 "schedule": {"minute": "0", "hour": "8", "day": "*", "month": "*", "weekday": "*", "timezone": "Europe/Prague"},
 "schedule_anchor": null, "last_result_preview": "", "last_result_truncated": false, "read_only": false}]}
```

### `GET task_get`
Keyed. In: `?task_id=...`. Out: a `Task` with `prompt`, `system_prompt` and `last_result` added.
`404 task_not_found`.

```json
{"ok": true, "task": {"uuid": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43", "name": "Morning news", "state": "idle", "plugin_name": null, "attachments": [], "project_name": null, "project_color": null,
 "created_at": "2026-12-03T09:00:12.004000+01:00", "updated_at": "2026-12-03T09:00:12.004000+01:00",
 "last_run": null, "next_run": "2026-12-04T08:00:00+01:00", "context_id": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43",
 "dedicated_context": true, "project": {"name": null, "color": null}, "type": "scheduled",
 "schedule": {"minute": "0", "hour": "8", "day": "*", "month": "*", "weekday": "*", "timezone": "Europe/Prague"},
 "schedule_anchor": null, "last_result_preview": "", "last_result_truncated": false, "read_only": false,
 "prompt": "Read the news and give me five lines.", "system_prompt": "", "last_result": ""}}
```

### `POST task_create`
Keyed. In: `{"name": "...", "prompt": "...", "system_prompt": "" (optional), "schedule": {"minute", "hour",
"day", "month", "weekday"}}` (cron fields; a missing field is `*`). `400 bad_request`, `400 bad_schedule`.

```json
{"ok": true, "task": {"uuid": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43", "name": "Morning news", "state": "idle", "plugin_name": null, "attachments": [], "project_name": null, "project_color": null,
 "created_at": "2026-12-03T09:00:12.004000+01:00", "updated_at": "2026-12-03T09:00:12.004000+01:00",
 "last_run": null, "next_run": "2026-12-04T08:00:00+01:00", "context_id": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43",
 "dedicated_context": true, "project": {"name": null, "color": null}, "type": "scheduled",
 "schedule": {"minute": "0", "hour": "8", "day": "*", "month": "*", "weekday": "*", "timezone": "Europe/Prague"},
 "schedule_anchor": null, "last_result_preview": "", "last_result_truncated": false, "read_only": false}}
```

### `POST task_delete`
Keyed. In: `{"task_id": "..."}`. A running task is stopped first; its own chat is removed with it.
`404 task_not_found`.

```json
{"ok": true, "task_id": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43"}
```

### `POST task_run`
Keyed. In: `{"task_id": "..."}`. Starts one run now. `409 task_busy`, `409 task_disabled`,
`404 task_not_found`. The result comes in the what-is-new list.

```json
{"ok": true, "task": {"uuid": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43", "name": "Morning news", "state": "running", "plugin_name": null, "attachments": [], "project_name": null, "project_color": null,
 "created_at": "2026-12-03T09:00:12.004000+01:00", "updated_at": "2026-12-03T09:00:12.004000+01:00",
 "last_run": "2026-12-03T14:58:40.120000+01:00", "next_run": "2026-12-04T08:00:00+01:00", "context_id": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43",
 "dedicated_context": true, "project": {"name": null, "color": null}, "type": "scheduled",
 "schedule": {"minute": "0", "hour": "8", "day": "*", "month": "*", "weekday": "*", "timezone": "Europe/Prague"},
 "schedule_anchor": null, "last_result_preview": "", "last_result_truncated": false, "read_only": false}}
```

### `POST task_enable`
Keyed. In: `{"task_id": "..."}`. The task's state becomes `idle`. On a running task: `409 task_busy`.

```json
{"ok": true, "task": {"uuid": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43", "name": "Morning news", "state": "idle", "plugin_name": null, "attachments": [], "project_name": null, "project_color": null,
 "created_at": "2026-12-03T09:00:12.004000+01:00", "updated_at": "2026-12-03T09:00:12.004000+01:00",
 "last_run": null, "next_run": "2026-12-04T08:00:00+01:00", "context_id": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43",
 "dedicated_context": true, "project": {"name": null, "color": null}, "type": "scheduled",
 "schedule": {"minute": "0", "hour": "8", "day": "*", "month": "*", "weekday": "*", "timezone": "Europe/Prague"},
 "schedule_anchor": null, "last_result_preview": "", "last_result_truncated": false, "read_only": false}}
```

### `POST task_disable`
Keyed. In: `{"task_id": "..."}`. The task's state becomes `disabled`. A run in progress ends normally;
no new run starts.

```json
{"ok": true, "task": {"uuid": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43", "name": "Morning news", "state": "disabled", "plugin_name": null, "attachments": [], "project_name": null, "project_color": null,
 "created_at": "2026-12-03T09:00:12.004000+01:00", "updated_at": "2026-12-03T09:00:12.004000+01:00",
 "last_run": null, "next_run": "2026-12-04T08:00:00+01:00", "context_id": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43",
 "dedicated_context": true, "project": {"name": null, "color": null}, "type": "scheduled",
 "schedule": {"minute": "0", "hour": "8", "day": "*", "month": "*", "weekday": "*", "timezone": "Europe/Prague"},
 "schedule_anchor": null, "last_result_preview": "", "last_result_truncated": false, "read_only": false}}
```

### `POST client_info`
Keyed. In: `{"tz": "Europe/Prague"}`. Send it at every start and when the phone's zone changes.

```json
{"ok": true, "tz": "Europe/Prague"}
```

What a refusal means for the app:
- `400 bad_timezone`: the server does not know this zone name (empty, over 64 characters, or not in
  its time zone list). The zone stored before stays; with none stored, the tasks this phone makes run
  in Agent Zero's zone. Everything else works. The app does not send the same name again until the
  phone's zone changes, and it may say that tasks use the server's zone.
- Every other code means what it means on any keyed route (`401`: pair again; `409`: update; `429`:
  wait; `503`: the plugin is off). None of them changes the stored zone.

### `GET files_get`
Keyed. In: `?path=...` (absolute, or relative to Agent Zero's work folder). Out: the file as a download.
It serves only files under Agent Zero's work folder, its projects folder and this plugin's attachment
folder, read from Agent Zero at each call. Outside them (also by `..` or a symlink): `403 path_forbidden`,
whether or not the file exists. A missing file inside them: `404 not_found`. Over 500 MB: `413 file_too_large`.

### The what-is-new list

Rows wait here until the phone reads them; each phone has its own rows and never sees another phone's.
A row is made when:
- (1.1) Agent Zero's own bell (the web page's notifications) gets an item that is not a progress bar
  (`kind: "alert"`; `level` is Agent Zero's type: `info`, `success`, `warning` or `error`; `title` is
  the item's title, or the level's word when it has none; `preview` its message; `created_at` the time
  Agent Zero made it). An item sent again (also under the same id) is a new row; reading it in the web
  page is not. A phone with an open socket gets it within 5 seconds; otherwise it waits at most 60
  seconds for Agent Zero's job loop. Agent Zero keeps its bell in memory only, so an item made and lost
  to a restart before either copy never reaches the list. What the bell held before the plugin was
  first installed is not copied; what it got while the plugin was turned off is copied when it is
  turned on again, if Agent Zero still holds it;
- a scheduled run ends with a result (`kind: "task_result"`);
- a scheduled run ended with no result: stopped, failed or deleted (`kind: "task_no_result"`; `preview`
  is the error text or "The run ended with no result."). It shows the next time a phone reads the list,
  the count or the tasks. A run stopped before its agent starts leaves no row: the plugin first sees a
  scheduled run when its agent starts. In Agent Zero's own development mode (a developer's setup,
  never a normal install) another process runs the scheduled tasks, so this check can mark a run that
  is still going as ended with no result.
Since plugin 0.2.0 a chat reply makes no row (`kind: "reply"` was 1.0's); the first start of 0.2.0
removes the `reply` rows 0.1.x made. Apart from the bell's rule above, nothing is recorded while the
plugin is turned off. A phone paired later does not get older rows. Each
phone keeps its newest 500 rows.
A scheduled run counts only in the task's own chat (the start hook compares the task's `context_id`
with the chat). No door record covers this check: no public Agent Zero 2.16 route builds a task that
runs in another chat.

A `Row` is one item of `inbox_list`'s `items`. `preview` is at most 300 characters; `created_at` is in
seconds. A task row has a `context_id` and a `task_uuid`; an `alert` row has neither (both `null`).
(1.1) `level` is set on an `alert` row and `null` on every other row.

### `GET inbox_list`
Keyed. In: `?limit=50&before_id=` (`limit` 1-100, 50 when left out; `before_id` for older pages).
Newest first.

```json
{"ok": true, "items": [
  {"id": 18, "kind": "task_result", "context_id": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43",
   "task_uuid": "9c1f2a4e-7b3d-4e8a-9f60-2d5c8b1a7e43", "title": "Morning news", "preview": "Five lines.",
   "created_at": 1764831601.2, "read": false, "level": null},
  {"id": 17, "kind": "alert", "context_id": null, "task_uuid": null, "title": "Disk almost full",
   "preview": "The data disk is 91% full.", "created_at": 1764770290.9, "read": true, "level": "warning"}],
 "unread": 1}
```

### `GET inbox_unread_count`
Keyed.

```json
{"ok": true, "unread": 3}
```

### `POST inbox_mark_read`
Keyed. In: `{"ids": [17, 18]}` (1-200) or `{"all": true}` or `{"context_id": "..."}` (every row of that chat;
send it when the app opens the chat).

```json
{"ok": true, "changed": 2}
```


### `POST inbox_delete`
Keyed. In: `{"ids": [17]}` (1-200) or `{"all": true}`. Another phone's ids delete nothing.

```json
{"ok": true, "deleted": 1}
```

### The live socket (`/ws`)

**Connect.** Socket.IO 5 over Engine.IO 4 (python-socketio 5 on the server):

- URL: `<server>/socket.io/?EIO=4&transport=websocket` (the Socket.IO path is Agent Zero's default,
  `/socket.io/`); namespace `/ws`. The websocket transport works from the first request; HTTP
  long-polling works too.
- `Origin` header: required. Its scheme, host and port must equal the address the phone dialled
  (`https://host:port`; a left-out port counts as 443 for `https`). A missing or different `Origin`
  is refused at the handshake. Agent Zero also accepts the host of `X-Forwarded-Host` behind a proxy.
- Namespace connect auth: `{"handlers": ["plugins/a0_pocket/v1/ws"]}`. The list names the plugin's
  socket handler; no login cookie and no CSRF token are needed.
- The server pings every 45 s and drops a client that does not answer in 120 s (Agent Zero's
  defaults; its owner can change them). A Socket.IO client answers by itself.

Then, within 10 seconds:

1. `hello` `{"key": "<device_id>.<key>", "contract": "1.2"}`, sent WITH an acknowledgement.
2. `subscribe` `{"context_id": "...", "log_guid": "...", "from_version": 31}`, with an acknowledgement.
   Without `from_version` the socket sends only what happens from now on. One subscription per
   socket; a new `subscribe` replaces it. `unsubscribe` `{}` ends it (answer `{"ok": true}`).

**The answer (acknowledgement).** Agent Zero wraps the plugin's answer. The ack argument is ONE
object; the plugin's own answer is `results[0].data`:

```json
{"correlationId": "1f0c6a52-9d3e-4b71-8a2c-5e7d9b4f3a10", "results": [
 {"handlerId": "<the plugin's handler>", "ok": true, "correlationId": "1f0c6a52-9d3e-4b71-8a2c-5e7d9b4f3a10",
  "data": {"ok": true, "device_id": "ph-947d1cb1df1e923c", "contract": "1.2"}}]}
```

- `results[0].ok` is Agent Zero's own flag (the handler ran). The plugin's answer is `data`, with its
  own `ok`. A refused `subscribe` is `results[0].ok: true` with
  `data` = `{"ok": false, "error": {"code": "chat_not_found", "message": "This chat does not exist on the server."}}`.
- `results[0].ok: false` (with `error: {"code", "error"}`, Agent Zero's codes such as `HANDLER_ERROR`)
  is a server failure: treat it as `server_error`.
- `handlerId` and `correlationId` are Agent Zero's; the app does not depend on their text.
  `durationMs` may be there too.
- `results` is EMPTY for an event the plugin ignores (an unknown name). A refused `hello` gets no
  answer at all: the server closes the socket first.

The answers, as `results[0].data`:

```json
{"ok": true, "device_id": "ph-947d1cb1df1e923c", "contract": "1.2"}
```

```json
{"ok": true, "context_id": "jxClhDed"}
```

A socket with no valid key gets **no event** and is closed: no `hello` in 10 s, a wrong or removed key,
a wrong contract MAJOR, the plugin turned off, or a 4th socket of one phone (at most 3). The app calls
`GET session` to learn why. A removed phone's subscribed socket closes within 5 seconds, and it can
start no new subscription. Unknown event names are ignored.

**The events.** The server sends one event name, `a0pocket`. Its one argument is Agent Zero's
envelope; the plugin's event is the envelope's `data`:

```json
{"handlerId": "<the plugin's handler>", "eventId": "8d2b6f1e-4a7c-4e93-b05d-1c9e3f7a2b64",
 "correlationId": "c3e9a1f7-5b2d-4c86-9e04-7a1f6d3b8e25", "ts": "2026-12-03T13:58:41.002Z",
 "data": {"type": "state", "context_id": "jxClhDed", "running": false, "paused": false,
          "log_guid": "bfc3a82f-dfbb-4337-bfe2-0e818bd2eacb", "log_version": 29}}
```

`handlerId`, `eventId`, `correlationId` and `ts` are Agent Zero's; the app reads only `data`. `data`
is one of:

| `type` | Fields | When |
|---|---|---|
| `delta` | `context_id, message_id, no, replace, text` | the reply grows: `text` is the new part; `replace: true` means "this is the whole text so far" |
| `message` | `context_id` + a `Message` | a user message, or a reply that is final |
| `activity` | `context_id, no, kind, heading` | the agent uses a tool (`kind`: tool, code_exe, browser, mcp, subagent) |
| `state` | `context_id, running, paused, log_guid, log_version` | running or paused changed |
| `reset` | `context_id, log_guid` | the chat was reset: drop what you have and read the history again |
| `chat_gone` | `context_id` | the chat was deleted; the subscription ends |
| `inbox` (1.1) | `unread, newest_id` | after the `hello` (subscribed or not): once about 1 second after it, then each time this phone's unread count or newest what-is-new row id changes (checked every 2.5 seconds). It has no `context_id`. `newest_id` is 0 when the list is empty |

One `data` of each type:

```json
{"type": "delta", "context_id": "jxClhDed", "message_id": "e2a7c9d4-1b6f-4a83-9e05-7c4d2f8b1a36", "no": 3,
 "replace": false, "text": "Two meet"}
```

```json
{"type": "message", "context_id": "jxClhDed", "no": 3, "id": "e2a7c9d4-1b6f-4a83-9e05-7c4d2f8b1a36",
 "role": "assistant", "content": "Two meetings.", "timestamp": 1764770290.87, "final": true, "attachments": []}
```

```json
{"type": "activity", "context_id": "jxClhDed", "no": 2, "kind": "tool", "heading": "Using tool 'search_engine'"}
```

```json
{"type": "state", "context_id": "jxClhDed", "running": false, "paused": false,
 "log_guid": "bfc3a82f-dfbb-4337-bfe2-0e818bd2eacb", "log_version": 29}
```

```json
{"type": "reset", "context_id": "jxClhDed", "log_guid": "6a4d1e8b-2f3c-4b97-a05e-9c8d7b1f2e43"}
```

```json
{"type": "chat_gone", "context_id": "jxClhDed"}
```

```json
{"type": "inbox", "unread": 2, "newest_id": 19}
```

On a subscription, the first `delta` of each message has `replace: true` (the whole text so far, also
after a replay from `from_version`); later deltas of it add. A replay sends a finished message as one
`message` event, never as deltas.
The events of one reply arrive in order. A `message` with a `no` the app already holds replaces
that message. After a new `subscribe`, one late event of the old chat can still arrive: the app
drops every chat event whose `context_id` is not the chat it subscribed to last (`inbox` has none and is
never dropped). The app may send
`subscribe` right after `hello`, without waiting for the hello's answer. A phone may also receive Agent Zero's own events on the
shared namespace; it ignores every event name but `a0pocket`.
