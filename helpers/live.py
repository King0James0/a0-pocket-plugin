"""Which phone sockets are open now, and the limit of 3 per phone.

The list is kept ON Agent Zero's shared WsManager object, not in this module: Agent Zero reloads
every user plugin's modules when any plugin's Python changes (helpers/plugins.py:197-213), and a
module-level dict would then forget sockets that are still open. The manager lives as long as the
process, like the sockets (helpers/ui_server.py:123-124). Nothing here touches the disk; a restart
closes every socket anyway.
"""

from __future__ import annotations

import threading

MAX_PER_DEVICE = 3
_ATTR = "_a0pocket_live"
_FALLBACK: dict = {}


def _state() -> dict:
    try:
        from helpers.ws_manager import get_shared_ws_manager

        holder = get_shared_ws_manager().__dict__
    except Exception:
        holder = _FALLBACK
    return holder.setdefault(_ATTR, {"lock": threading.Lock(), "sid_device": {}})


def add(device_id: str, sid: str) -> bool:
    """False when this phone already has MAX_PER_DEVICE sockets open."""
    s = _state()
    with s["lock"]:
        if sum(1 for d in s["sid_device"].values() if d == device_id) >= MAX_PER_DEVICE:
            return False
        s["sid_device"][sid] = device_id
        return True


def remove(sid: str) -> None:
    s = _state()
    with s["lock"]:
        s["sid_device"].pop(sid, None)


def counts() -> dict[str, int]:
    s = _state()
    with s["lock"]:
        out: dict[str, int] = {}
        for d in s["sid_device"].values():
            out[d] = out.get(d, 0) + 1
        return out
