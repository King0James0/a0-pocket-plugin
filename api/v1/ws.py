"""Live chat events for one phone socket, on Agent Zero's shared /ws namespace.

The phone connects with auth {"handlers": ["plugins/a0_pocket/v1/ws"]} and an Origin equal to the
address it dialled (helpers/ws.py). Agent Zero's login and CSRF checks are OFF for this handler;
the phone proves its KEY in its first event, "hello", within 10 s, or the socket is closed.

Two event loops (helpers/ws.py, helpers/ws_manager.py):
- on_connect / on_disconnect run on the socket server's own loop;
- process() runs on Agent Zero's ONE shared "WsHandlers" worker loop, used by every ws handler.
So: nothing in process() or the poll may block (SQLite goes to asyncio.to_thread); the poll task
lives on the worker loop and is cancelled thread-safely (as plugins/_a0_connector does); a timer
is cancelled on the loop that made it.

One handler object per socket, so per-socket state lives on `self`. Live events come from POLLING
the chat's log, like the connector: it also streams a turn started in the web UI, and
running/paused come from the same read.
"""

from __future__ import annotations

import asyncio

from helpers.ws import WsHandler
from usr.plugins.a0_pocket.helpers import auth, chats, contract, inbox, live, phone_api

EVENT = "a0pocket"
HELLO_DEADLINE_S = 10
POLL_S = 0.25
PAGE = 200            # log updates read per tick at most (bounded work per socket)
RECHECK_S = 2.5       # a removed key or a disabled plugin ends the stream within this; a new
                      # what-is-new row reaches the phone within this (the `inbox` event)
FIRST_S = 1           # the first watch tick (and the first `inbox` event) comes this long after the hello
TAIL = 64             # chars kept to notice that a streamed text was rewritten, not grown


class _Gone(Exception):
    """The socket is no longer connected: stop quietly."""


class PhoneWs(WsHandler):

    @classmethod
    def requires_auth(cls) -> bool:
        return False

    @classmethod
    def requires_csrf(cls) -> bool:
        return False

    # ---- lifecycle (socket server loop) ------------------------------------------------------

    async def on_connect(self, sid: str) -> None:
        self._sid = sid
        self._device: dict | None = None
        self._closed = False
        self._task: asyncio.Task | None = None
        self._watcher: asyncio.Task | None = None
        self._hello_lock: asyncio.Lock | None = None
        self._timeout_task: asyncio.Task | None = None
        self._server_loop = asyncio.get_running_loop()
        self._deadline = self._server_loop.call_later(HELLO_DEADLINE_S, self._hello_timeout)

    def _hello_timeout(self) -> None:
        # Keep a reference: asyncio holds tasks only weakly.
        self._timeout_task = self._server_loop.create_task(self._close("hello_timeout"))

    async def on_disconnect(self, sid: str) -> None:
        self._closed = True
        self._deadline.cancel()
        self._stop_poll()
        self._stop_task(self._watcher)
        live.remove(self._sid)

    # ---- events (WsHandlers worker loop) -----------------------------------------------------

    async def process(self, event: str, data: dict, sid: str) -> dict | None:
        if self._closed:
            return None
        data = data if isinstance(data, dict) else {}
        # Agent Zero may run two events of one socket at once. Every event waits for a hello that is
        # still being checked, so a subscribe sent before the hello's answer does not close a good
        # phone. All process() calls run on one loop, so the lazy create is safe.
        if self._hello_lock is None:
            self._hello_lock = asyncio.Lock()
        if event == "hello":
            async with self._hello_lock:
                return await self._hello(data)
        async with self._hello_lock:
            pass
        if self._closed:
            return None
        if self._device is None:
            await self._close("key_missing")
            return None
        if event == "subscribe":
            return await self._subscribe(data)
        if event == "unsubscribe":
            self._stop_poll()
            return {"ok": True}
        return None                                                    # unknown events are ignored

    async def _hello(self, data: dict) -> dict | None:
        if self._device is not None:
            return {"ok": True, "device_id": self._device["id"]}
        if not phone_api.plugin_enabled():
            await self._close("plugin_disabled")
            return None
        value = str(data.get("contract") or "")
        problem = contract.check(value, phone_api.plugin_version())
        if problem:
            await self._close(problem["code"])
            return None
        try:
            device = await asyncio.to_thread(auth.verify, str(data.get("key") or ""), value)
        except auth.AuthError as e:
            await self._close(e.code)                                  # key_missing | key_invalid | too_many_attempts
            return None
        if self._closed:                                               # the deadline fired during the check
            return None
        if not live.add(device["id"], self._sid):
            await self._close("too_many_sockets")
            return None
        if self._closed:                                               # disconnected between the check and add
            live.remove(self._sid)
            return None
        self._device = device
        self._server_loop.call_soon_threadsafe(self._deadline.cancel)
        self._watcher = asyncio.get_running_loop().create_task(self._watch())
        return {"ok": True, "device_id": device["id"], "contract": contract.CONTRACT_VERSION}

    async def _watch(self) -> None:
        """Every RECHECK_S from the hello on, subscribed or not: a removed phone or a disabled
        plugin closes the socket; Agent Zero's new bell items are copied, and an `inbox` event goes
        out when this phone's unread count or newest row changed (the first one right after the
        hello)."""
        sent = None
        try:
            await asyncio.sleep(FIRST_S)              # a socket that closes at once costs no worker thread
            while not self._closed:
                if not phone_api.plugin_enabled():
                    await self._close("plugin_disabled")
                    return
                now, exists = await asyncio.to_thread(self._tick, self._device["id"])     # ONE thread call a tick
                if not exists:                                         # read AFTER the state: a removed
                    await self._close("key_removed")                   # phone gets no event
                    return
                if now != sent:
                    await self._emit({"type": "inbox", "unread": now[0], "newest_id": now[1]})
                    sent = now
                await asyncio.sleep(RECHECK_S)
        except (asyncio.CancelledError, _Gone):
            return
        except Exception as e:
            phone_api._log_error(f"ws watch failed device={self._device_id()}: {type(e).__name__}: {e}")
            await self._close("server_error")

    @staticmethod
    def _tick(device_id: str) -> tuple[tuple[int, int], bool]:
        """The watch's blocking part, run in a worker thread: copy the bell, read this phone's state,
        then check the phone still exists."""
        inbox.sync_alerts()
        return inbox.state(device_id), auth.device_exists(device_id)

    async def _subscribe(self, data: dict) -> dict | None:
        if not await asyncio.to_thread(auth.device_exists, self._device["id"]):
            await self._close("key_removed")                           # removed after its hello
            return None
        try:
            ctx = chats.get_only(data.get("context_id"))               # GET-ONLY: never creates
        except chats.ChatNotFound as e:
            return {"ok": False, "error": {"code": e.code, "message": e.message}}
        raw = data.get("from_version")
        try:
            start = None if raw in (None, "") else max(0, int(raw))
        except (TypeError, ValueError):
            return {"ok": False, "error": {"code": "bad_request",
                                           "message": "from_version must be a whole number."}}
        self._stop_poll()                                              # ONE subscription per socket
        self._task = asyncio.get_running_loop().create_task(
            self._poll(ctx.id, start, str(data.get("log_guid") or "")))
        return {"ok": True, "context_id": ctx.id}

    # ---- the poll ----------------------------------------------------------------------------

    async def _poll(self, cid: str, start: int | None, guid: str) -> None:
        sent: dict[int, tuple[int, str]] = {}      # item no -> (chars sent, last TAIL chars); items still streaming
        last_state = None
        try:
            log = chats.get_only(cid).log
            if guid and guid != log.guid:
                cursor = 0
                await self._emit({"type": "reset", "context_id": cid, "log_guid": log.guid})
            else:
                cursor = len(log.updates) if start is None else start   # no from_version = live only
            guid = log.guid
            while not self._closed:
                try:
                    ctx = chats.get_only(cid)
                except chats.ChatNotFound:
                    await self._emit({"type": "chat_gone", "context_id": cid})
                    return
                log = ctx.log
                if log.guid != guid:                                   # the chat was reset
                    guid, cursor = log.guid, 0
                    sent.clear()
                    await self._emit({"type": "reset", "context_id": cid, "log_guid": guid})
                total = len(log.updates)
                end = min(cursor + PAGE, total)
                out = log.output(start=cursor, end=end)                # each changed item once
                for item in out.items:
                    await self._item(cid, item, sent)
                cursor = out.end
                state = (ctx.is_running(), bool(ctx.paused))
                if state != last_state:
                    last_state = state
                    await self._emit({"type": "state", "context_id": cid, "running": state[0],
                                      "paused": state[1], "log_guid": guid, "log_version": cursor})
                await asyncio.sleep(0 if end < total else POLL_S)
        except (asyncio.CancelledError, _Gone):
            return
        except Exception as e:
            phone_api._log_error(f"ws poll failed device={self._device_id()} chat={cid}: "
                                 f"{type(e).__name__}: {e}")
            await self._close("server_error")

    async def _item(self, cid: str, item: dict, sent: dict) -> None:
        m = chats.message_from_item(item)
        if m is None:
            a = chats.activity_from_item(item)
            if a:
                await self._emit({"type": "activity", "context_id": cid, **a})
            return
        no, text = m["no"], m["content"]
        if m["final"]:
            sent.pop(no, None)
            await self._emit({"type": "message", "context_id": cid, **m})
            return
        length, tail = sent.get(no, (0, ""))
        if length and (len(text) < length or text[length - len(tail):length] != tail):
            # Agent Zero rewrote the text (for example its middle cut of a long reply): send it whole.
            await self._emit({"type": "delta", "context_id": cid, "message_id": m["id"], "no": no,
                              "replace": True, "text": text})
        elif len(text) > length:                   # the first delta of a subscription is the whole text so far
            await self._emit({"type": "delta", "context_id": cid, "message_id": m["id"], "no": no,
                              "replace": length == 0, "text": text[length:]})
        else:
            return
        sent[no] = (len(text), text[-TAIL:])

    # ---- sending and closing -----------------------------------------------------------------

    def _connected(self) -> bool:
        with self.manager.lock:
            return (self.namespace, self._sid) in self.manager.connections

    async def _emit(self, payload: dict) -> None:
        """Check before EVERY send: emit_to would else buffer for a known but gone sid."""
        if self._closed or not self._connected():
            raise _Gone()
        try:
            await self.emit_to(self._sid, EVENT, payload)
        except Exception:
            raise _Gone()

    async def _close(self, reason: str) -> None:
        """Disconnect with NO event (plan P2a: a socket with no valid key gets no event and is
        closed). The app learns why from GET session. The reason goes to Agent Zero's log only."""
        if self._closed or (reason == "hello_timeout" and self._device is not None):
            return
        self._closed = True
        self._stop_poll()
        self._stop_task(self._watcher)
        live.remove(self._sid)
        if reason not in ("hello_timeout", "key_missing"):
            phone_api._log_error(f"ws closed device={self._device_id()} reason={reason}")
        run = getattr(self.manager, "_run_on_dispatcher_loop", None)  # PRIVATE in A0 2.16
        if run is not None:
            try:
                await run(self.socketio.disconnect(self._sid, namespace=self.namespace))
            except Exception:
                pass

    def _stop_poll(self) -> None:
        task, self._task = self._task, None
        self._stop_task(task)

    @staticmethod
    def _stop_task(task: asyncio.Task | None) -> None:
        if task is None or task.done():
            return
        try:
            if task is asyncio.current_task():
                return                                                 # closing from inside the task
        except RuntimeError:
            pass
        task.get_loop().call_soon_threadsafe(task.cancel)

    def _device_id(self) -> str:
        return self._device["id"] if self._device else "-"
