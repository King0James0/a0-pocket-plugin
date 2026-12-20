"""Chat helpers shared by the phone routes and the live-events socket.

GET-ONLY RULE: a read never creates a chat. Look a chat up with `get_only` (AgentContext.get), never
with `use_context`, which creates one for an unknown ID (helpers/context_utils.py:25-35). Only
`create` makes a chat; `chat_create` and a `chat_send` with no chat ID call it.

The phone sees every USER chat (the web UI's list), never a scheduler or background chat.
"""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path

from usr.plugins.a0_pocket.helpers import phone_api, setup

DATA_KEY = "a0pocket"
ATTACH_DIR = "attachments"
ACTIVITY_TYPES = ("tool", "code_exe", "browser", "mcp", "subagent")
HEADING_MAX = 200
INLINE_TYPES = ("image/", "audio/", "video/")
INLINE_EXACT = ("application/pdf", "text/plain")


class ChatNotFound(phone_api.Refusal):
    def __init__(self, context_id: str = ""):
        super().__init__(404, "chat_not_found", "This chat does not exist on the server.")
        self.context_id = context_id


def BadInput(code: str, message: str, status: int = 400) -> phone_api.Refusal:
    return phone_api.Refusal(status, code, message)


PLAIN_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def is_listed(ctx) -> bool:
    """The web UI's own rule (helpers/state_snapshot.py): a BACKGROUND chat is not listed, and a
    scheduled task's dedicated chat (a task whose uuid and context_id are this chat's ID) goes to
    the task list, not the chat list. A task chat is a plain USER chat in 2.16, so its type alone
    does not tell.
    Also not listed: a chat whose ID is not one plain name. Agent Zero's own IDs are 8 letters and
    digits, but core api/chat_create.py takes any string, and core and this plugin build folder
    paths from the ID (persist_chat, the attachments), so "../.." must never reach them."""
    from agent import AgentContextType
    from helpers.task_scheduler import TaskScheduler

    if not isinstance(ctx.id, str) or not PLAIN_ID.fullmatch(ctx.id):
        return False
    if ctx.type == AgentContextType.BACKGROUND:
        return False
    task = TaskScheduler.get().get_task_by_uuid(ctx.id)
    return not (task is not None and task.context_id == ctx.id)


def get_only(context_id, listed_only: bool = True):
    """The chat, or ChatNotFound. Never creates. With listed_only (every chat route), a task's own
    chat or a background chat is 'not found' too; the task routes pass listed_only=False."""
    from agent import AgentContext

    cid = str(context_id or "").strip()
    ctx = AgentContext.get(cid) if PLAIN_ID.fullmatch(cid) else None   # both modes: never an ID with path parts
    if ctx is None or (listed_only and not is_listed(ctx)):
        raise ChatNotFound(cid)
    return ctx


def create(lock, device_id: str, project: str | None = None):
    """A new USER chat: the steps of core api/chat_create.py without 'inherit from the current
    chat' (a phone has no current chat) and without set_current (that is the web UI's choice).
    With `project` (a name folders.check_project passed), the chat starts in it, as core's
    explicit `project_name` does."""
    from agent import AgentContext, AgentContextType
    from helpers import projects
    from helpers.state_monitor_integration import mark_dirty_all
    from initialize import initialize_agent

    with lock:
        ctx = AgentContext(config=initialize_agent(), type=AgentContextType.USER)
        if project:
            projects.activate_project(ctx.id, project, mark_dirty=False)
        projects.reconcile_agent_profile(ctx, projects.get_context_project_name(ctx))
        ctx.set_data(DATA_KEY, {"device": device_id})
    mark_dirty_all(reason="a0_pocket.chat_create")
    return ctx


def summary(ctx) -> dict:
    out = ctx.output()
    return {
        "id": ctx.id,
        "name": ctx.name or "",
        "created_at": out.get("created_at"),
        "last_message": out.get("last_message"),
        "running": bool(out.get("running")),
        "paused": bool(out.get("paused")),
        "log_guid": out.get("log_guid"),
        "log_version": out.get("log_version"),
        "made_by_phone": bool((ctx.get_data(DATA_KEY) or {}).get("device")),
    }


def listed_sorted() -> list:
    from agent import AgentContext

    chats = [c for c in AgentContext.all() if is_listed(c)]
    chats.sort(key=lambda c: c.last_message.timestamp() if c.last_message else 0, reverse=True)
    return chats


def message_from_item(item: dict) -> dict | None:
    """One log item (helpers/log.py output()) -> one phone message, or None. Only the TOP agent's
    user and response items are chat messages. A response is final when its kvps say finished
    (tools/response.py); a user item is final at once."""
    t = item.get("type")
    if int(item.get("agentno") or 0) != 0 or t not in ("user", "response"):
        return None
    kvps = item.get("kvps") or {}
    return {
        "no": item.get("no"),
        "id": item.get("id") or f"log-{item.get('no')}",
        "role": "user" if t == "user" else "assistant",
        "content": item.get("content") or "",
        "timestamp": item.get("timestamp"),
        "final": t == "user" or bool(kvps.get("finished")),
        "attachments": [str(a) for a in (kvps.get("attachments") or [])],
    }


def activity_from_item(item: dict) -> dict | None:
    if int(item.get("agentno") or 0) != 0 or item.get("type") not in ACTIVITY_TYPES:
        return None
    return {"no": item.get("no"), "kind": item.get("type"),
            "heading": str(item.get("heading") or "")[:HEADING_MAX]}


def history(ctx, before_no=None, limit: int = 50) -> tuple[list[dict], int]:
    out = ctx.log.output(start=0)
    msgs = [m for m in (message_from_item(i) for i in out.items) if m]
    msgs.sort(key=lambda m: m["no"])
    if before_no is not None:
        msgs = [m for m in msgs if m["no"] < before_no]
    return msgs[-limit:], out.end


def int_arg(value, default: int, low: int, high: int, name: str) -> int:
    if value in (None, ""):
        return default
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise BadInput("bad_request", f"{name} must be a whole number.")
    return max(low, min(n, high))


# ---- attachments ---------------------------------------------------------------------------

def attach_dir(context_id: str) -> Path:
    """The chat's attachment folder. Callers pass a listed chat's ID (is_listed refuses one that is
    not a plain name); this check is the second fence, so a path can never leave the folder."""
    if not isinstance(context_id, str) or not PLAIN_ID.fullmatch(context_id):
        raise ChatNotFound(str(context_id)[:64])
    return Path(setup.data_dir()) / ATTACH_DIR / context_id


def resolve_attachment(context_id: str, name: str) -> tuple[str, Path | None]:
    """('ok', path) | ('forbidden', None) | ('missing', None). Decide inside/outside on the RESOLVED
    path first, then existence, so a probe cannot learn which outside files exist."""
    name = str(name or "")
    if not name or "\x00" in name or "/" in name or "\\" in name or name in (".", "..") \
            or name.startswith("."):
        return "forbidden", None
    base = attach_dir(context_id).resolve()
    target = (base / name).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        return "forbidden", None
    if not target.is_file():
        return "missing", None
    return "ok", target


def new_attachment_name(filename: str) -> str | None:
    from helpers.security import safe_filename

    safe = safe_filename(os.path.basename(str(filename or "")))
    if not safe or safe.startswith("."):
        return None
    return f"{uuid.uuid4().hex[:12]}_{safe[:120]}"


def shown_name(stored: str) -> str:
    return stored.split("_", 1)[-1]


def safe_mimetype(path: Path) -> str:
    """Never serve HTML or script inline from Agent Zero's origin."""
    import mimetypes

    guess = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    if guess in INLINE_EXACT or (guess.startswith(INLINE_TYPES) and guess != "image/svg+xml"):
        return guess
    return "application/octet-stream"


# ---- send ----------------------------------------------------------------------------------

async def send(handler, data: dict, intervene: bool) -> dict:
    """The one send path for chat_send and chat_intervene (route files never import each other).
    Same order as core api/message.py: the user_message_ui extension, the log line, then
    communicate(). communicate() on a RUNNING chat is an intervention, so a plain send while busy
    intervenes too, exactly as core /message does."""
    from agent import UserMessage
    from helpers import extension
    from helpers import message_queue as mq

    text = str(data.get("text") or "").strip()
    names = data.get("attachments") or []
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names) or len(names) > 10:
        raise BadInput("bad_request", "attachments must be a list of up to 10 names.")
    cid = str(data.get("context_id") or "").strip()
    created = False
    if cid:
        ctx = get_only(cid)
    elif intervene:
        raise BadInput("bad_request", "Send the chat's context_id.")
    else:
        if names:
            # An upload needs a chat, so a new chat cannot hold these names: refuse BEFORE making one.
            raise BadInput("bad_request", "Attachments need the chat's context_id. Make the chat "
                                          "first (chat_create), upload to it, then send.")
        if not text:
            raise BadInput("bad_request", "Send text or an attachment.")
        ctx = create(handler.thread_lock, handler.device["id"])
        created = True
    paths = []
    for n in names:
        verdict, p = resolve_attachment(ctx.id, n)
        if verdict != "ok":
            raise BadInput("bad_attachment", f"This attachment is not in this chat: {n[:80]}")
        paths.append(str(p))
    if not text and not paths:
        raise BadInput("bad_request", "Send text or an attachment.")

    payload = {"message": text, "attachment_paths": paths}
    await extension.call_extensions_async("user_message_ui", agent=ctx.get_agent(), data=payload)
    if payload.get("model_not_configured"):
        if created:
            # The extension needs the chat's agent, so the chat exists already: remove it again, so
            # a refused send leaves no empty chat behind (as the attachments refusal makes none).
            from agent import AgentContext
            from helpers import persist_chat
            from helpers.state_monitor_integration import mark_dirty_all
            AgentContext.remove(ctx.id)
            persist_chat.remove_chat(ctx.id)
            mark_dirty_all(reason="a0_pocket.chat_send_refused")
        raise BadInput("model_not_configured",
                       "Agent Zero has no chat model set. Set one in Agent Zero's settings, then "
                       "send again.", status=409)
    text = payload.get("message", "")
    paths = payload.get("attachment_paths", [])

    was_running = ctx.is_running()
    msg_id = str(uuid.uuid4())
    mq.log_user_message(ctx, text, paths, message_id=msg_id, source=" (A0 Pocket)")
    ctx.communicate(UserMessage(message=text, attachments=paths, id=msg_id))
    return {"ok": True, "context_id": ctx.id, "message_id": msg_id,
            "intervened": was_running, "created": created}


def stop(ctx) -> dict:
    """Core's own stop (api/stop.py), imported like plugins/_commands does."""
    from api.stop import stop_context

    out = stop_context(ctx)
    return {"ok": True, "context_id": ctx.id, "stopped": bool(out.get("stopped"))}
