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
- **BUILT 2026-12-03, commit 71d960c.** **P2b — tasks, files, health details.** Bar: task routes match Agent Zero's scheduler; a file
  path outside the allowed folders is refused.
- **BUILT 2026-12-03, commit 71d960c.** **P4 — the what-is-new list.** Bar: a reply or a scheduled result that ends while the app is
  closed is in the list at the next open; one phone never sees another phone's rows.
- **BUILT 2026-12-03, commit c4ab10a (the route lines were measured through the door gate;
  `scripts/release_gate.py` itself first runs in the release round).** **P6 — the release gate on
  the newest Agent Zero.** Bar: one command, one PASS or FAIL line per
  route, for each supported Agent Zero version and `latest`.
- **BUILT 2026-12-03, commit c4ab10a.** **P7 — the gate document and the opsec sweep.** Bar:
  BUILD_GATE.md names the per-commit suite
  and the release gate; the sweep catches its planted control.

## Agent Zero gaps seen from the plugin (information; not plugin work unless a line says so)

Line numbers are Agent Zero 2.16. Its `helpers/defer.py` and `helpers/task_scheduler.py` are the same
in the v3 branch read on 2026-12-03.

- **A0: a chat reset can leave a scheduled task RUNNING for ever (MEASURED).** `api/chat_reset.py:13`
  calls `cancel_tasks_by_context(..., terminate_thread=True)`. `helpers/defer.py` `kill` cancels the run,
  and its `_drain_event_loop_tasks` (:255-268) then cancels EVERY task on the loop. That includes the
  inner task of the cancel handler's `asyncio.shield(self.update_task(task_uuid, state=TaskState.IDLE))`
  (`helpers/task_scheduler.py:1027-1033`), before that inner task can run. Nothing in 2.16 resets a stuck
  RUNNING: `get_due_tasks` wants IDLE (:679), the wrapper skips RUNNING (:919), and `run_task_by_uuid`
  raises "already running" (:813). Measured with 2.16's own `defer.py` (200 resets): 110/200 stayed
  RUNNING; the CONTROL `terminate_thread=False` gave 200/200 IDLE. The plugin's answer is the heal in
  `helpers/tasks.py` `scheduler()`. Bar: door record 4c (`stuck_run`) is green, and is red with the heal
  off.
- **A0: all scheduled runs share ONE loop, so stopping one run stops all of them (MEASURED).** Every run
  is `DeferredTask(thread_name=self.__class__.__name__)` (`helpers/task_scheduler.py:1068`), so all runs
  share the "TaskScheduler" loop. `kill(terminate_thread=True)` drains every task on that loop
  (`helpers/defer.py:255-268`). Three callers do this: a chat reset of one chat (`api/chat_reset.py:13`),
  core's own task delete (`plugins/_scheduler/api/scheduler_task_delete.py:37`), and
  `cancel_running_task` (:741). Each one cancels the scheduled runs of OTHER chats too. Measured: kill
  run A, and run B is cancelled too; in a 2.16 container, a delete with `terminate_thread=True` turned
  the other task's run into `task_no_result` rows. The plugin's own `task_delete` uses
  `terminate_thread=False`. Bar: door record 4d (`delete_one_of_two`) is green, and is red with
  `terminate_thread=True`.
- **BUILT 2026-12-20 in a0-pocket 0.3.0 Stage 3, commit d01b53d (CONTRACT.md names it)** **A0: in development mode the scheduler runs in ANOTHER process, so the heal could mark a live run
  idle (INFERRED, from reading only).** `helpers/job_loop.py:20-28`: when `runtime.is_development()`, the
  dev instance pauses the container's job loop and runs the jobs itself. The running-task registry
  (`TaskScheduler._running_deferred_tasks`, `task_scheduler.py:712-739`) belongs to each process. So in
  the container, a task that the dev process runs reads RUNNING with no registered run, and
  `tasks.run_alive` says False. This is only Agent Zero's own development setup, never a user install.
  Bar: CONTRACT.md or README names it, or the heal is skipped when `runtime.is_development()` is true.
- **BUILT 2026-12-20 in a0-pocket 0.3.0 Stage 3, commit d01b53d (CONTRACT.md says it)** **Plugin gap: a run cancelled BEFORE its agent starts gives no row (INFERRED).** The `runs` row is
  written by the monologue START hook (`_80_a0_pocket_run_start.py`), the earliest point a plugin sees a
  scheduled run. A reset or delete that lands between `_run_task` (`task_scheduler.py:1069-1071`) and
  the first `monologue` call (:1014) cancels a run that has no row, so no phone gets a
  `task_no_result`. The window is the steps before the hook: the preflight (:917-939), `on_run`,
  `_get_chat_context`, the attachments and `_persist_chat`. Bar: CONTRACT.md says "a run stopped before
  its agent starts leaves no row", or a door record shows a row for it (this needs an earlier hook
  than Agent Zero offers today).
- **Checked, not a gap: a stale `streaming_agent` after a cancel.** The loop drain lets `finally` blocks
  run (measured, 200/200), and `agent.py:559` clears `streaming_agent` first thing in its `finally`.
- **BUILT 2026-12-03, commit c5fad9d.** Found: the error is Agent Zero v3's own. v3 throws it on the
  FIRST modal of every browser session, whatever page it shows (its own pages too); this page opened
  after another modal has no error. The page check now opens the Plugins list first (the user's own
  path) and counts only the errors after this page opens: v3 and 2.16 PASS 191/191.
  **Door: the plugin page shows a script error on Agent Zero v3 only.** When the A0 Pocket page opens
  from the Plugins list on v3, the browser reports `RangeError: Maximum call stack size exceeded` in
  `/vendor/alpine/alpine.min.js`. Every other page record passes on v3 (the fields, the https
  sentence, the QR payload, the QR drawn on screen, the login warning). The same page on 2.16 has no
  error. Not yet known: whether the cause is in this page or in v3's own interface. Bar: a v3 run with
  a control (the Plugins list opened, our page not opened) shows which one throws; then either the page
  is fixed and the record is green on v3, or CONTRACT.md names it as Agent Zero's.
