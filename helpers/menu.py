"""The open chat's menu and gauge (plugin 0.2.0, plan items M1-M7): rename, pin, archive, compact, agent
profile, model preset, and how full the context window is.

Each item leans on Agent Zero by CALLING it, never by changing it: where Agent Zero has a route for the
job, its handler's own process() runs in this process, so the phone gets Agent Zero's exact rules and
sentences (for example "Cannot compact while agent is running"). Archive is the one item Agent Zero
does not have: it is A0 Pocket's own list (the `archived` table), and the chat stays in Agent Zero.

A built-in plugin that is missing or turned off makes its items unavailable: `chat_info` names them in
`unavailable` with one sentence each, and a call to one is a 409 `feature_unavailable` with it.
"""

from __future__ import annotations

import importlib
import time

from usr.plugins.a0_pocket.helpers import phone_api, store

# feature -> the built-in plugin it needs (agent profiles are core, so they are never unavailable)
NEEDS = {"rename": "_chat_naming", "pin": "_pin_to_top", "compact": "_chat_compaction",
         "model_preset": "_model_config", "context": "_model_config", "folders": "_sidebar_folders"}
WORDS = {"rename": "renaming a chat", "pin": "pinning a chat", "compact": "compacting a chat",
         "model_preset": "choosing a model preset", "context": "the context gauge",
         "folders": "the project folder view"}
NAME_MAX = 200


def unavailable() -> dict[str, str]:
    from helpers import plugins

    out = {}
    for feature, plugin in NEEDS.items():
        if plugins.get_toggle_state(plugin) != "enabled":
            out[feature] = (f"Agent Zero's built-in plugin {plugin} is turned off or missing, so "
                            f"{WORDS[feature]} is not available. Turn it on in Agent Zero's Plugins list.")
    return out


def require(feature: str) -> None:
    sentence = unavailable().get(feature)
    if sentence:
        raise phone_api.Refusal(409, "feature_unavailable", sentence, feature=feature)


async def a0_route(module: str, cls: str, payload: dict) -> dict:
    """Agent Zero's own route handler, run in this process. A refusal (its Response) becomes a Refusal
    with Agent Zero's own sentence."""
    from flask import Response

    out = await getattr(importlib.import_module(module), cls)(None, None).process(payload, None)
    if isinstance(out, Response):
        status = out.status_code if out.status_code >= 400 else 400
        raise phone_api.Refusal(status, "agent_zero_refused", out.get_data(as_text=True) or "Agent Zero refused this.")
    return out


# ---- archive: A0 Pocket's own list ----------------------------------------------------------

def archived_ids() -> set[str]:
    with store.connect() as con:
        return {r["context_id"] for r in con.execute("SELECT context_id FROM archived")}


def set_archived(context_id: str, archived: bool) -> None:
    with store.connect(write=True) as con:
        if archived:
            con.execute("INSERT OR IGNORE INTO archived(context_id, at) VALUES(?, ?)", (context_id, time.time()))
        else:
            con.execute("DELETE FROM archived WHERE context_id=?", (context_id,))


def pinned_ids() -> set[str]:
    if "pin" in unavailable():
        return set()
    from plugins._pin_to_top.helpers.pins import get_pins

    return set(get_pins().get("chat", {}))


# ---- chat_info ------------------------------------------------------------------------------

def info(ctx) -> dict:
    from helpers import projects, subagents

    off = unavailable()
    out = {"ok": True, "context_id": ctx.id, "name": ctx.name or "", "pinned": ctx.id in pinned_ids(),
           "archived": ctx.id in archived_ids(), "running": bool(ctx.is_running()),
           "tokens": None, "context_window": None, "unavailable": off}
    if "context" not in off:
        from plugins._model_config.helpers.model_config import get_chat_model_config

        agent = ctx.streaming_agent or ctx.agent0          # the gauge's rule (_context_window's route)
        window = agent.get_data(agent.DATA_NAME_CTX_WINDOW)
        window = window if isinstance(window, dict) else {}
        out["tokens"] = max(int(window.get("tokens") or 0), 0)
        out["context_window"] = max(int((get_chat_model_config(agent) or {}).get("ctx_length") or 0), 0)
    profiles = subagents.get_available_agents_dict(projects.get_context_project_name(ctx))
    out["agent_profile"] = ctx.agent0.config.profile or ""
    out["agent_profiles"] = [{"name": k, "label": v.title or k} for k, v in sorted(profiles.items())]
    out["model_preset"] = None
    if "model_preset" not in off:
        from plugins._model_config.helpers import model_config

        out["model_preset"] = {
            "effective": model_config.get_effective_preset_name(ctx.agent0),
            "chosen_here": bool(ctx.get_data("chat_model_override")),
            "allowed": bool(model_config.is_chat_override_allowed(ctx.agent0)),
            "names": [str(p.get("name")) for p in model_config.get_presets() if p.get("name")]}
    return out


# ---- chat_update: one change per call ---------------------------------------------------------

FIELDS = ("name", "pinned", "archived", "agent_profile", "model_preset")


async def update(ctx, input: dict) -> None:
    given = [f for f in FIELDS if f in input]
    if len(given) != 1:
        raise phone_api.Refusal(400, "bad_request", "Send exactly one of: " + ", ".join(FIELDS) + ".")
    field, value = given[0], input[given[0]]
    if field in ("pinned", "archived") and not isinstance(value, bool):
        raise phone_api.Refusal(400, "bad_request", f"{field} must be true or false.")
    if field in ("name", "agent_profile") and (not isinstance(value, str) or not value.strip()
                                              or len(value) > NAME_MAX):
        raise phone_api.Refusal(400, "bad_request", f"{field} must be text of 1 to {NAME_MAX} characters.")
    if field == "model_preset" and not (value is None or isinstance(value, str) and len(value) <= NAME_MAX):
        raise phone_api.Refusal(400, "bad_request", "model_preset must be a preset name, or null for the default.")

    if field == "name":
        require("rename")
        await a0_route("plugins._chat_naming.api.chat_name", "ChatName",
                       {"action": "save", "kind": "chat", "item_id": ctx.id, "name": value})
    elif field == "pinned":
        require("pin")
        if (ctx.id in pinned_ids()) != value:
            await a0_route("plugins._pin_to_top.api.toggle_pin", "TogglePin", {"kind": "chat", "item_id": ctx.id})
    elif field == "archived":
        set_archived(ctx.id, value)
    elif field == "agent_profile":
        await a0_route("api.agent_profile_set", "SetAgentProfile", {"context_id": ctx.id, "agent_profile": value})
    else:
        require("model_preset")
        payload = {"context_id": ctx.id, "action": "set_preset", "preset_name": value} if value \
            else {"context_id": ctx.id, "action": "clear"}
        await a0_route("plugins._model_config.api.model_override", "ModelOverride", payload)


# ---- chat_compact ---------------------------------------------------------------------------

async def compact(ctx, action: str) -> dict:
    if action not in ("stats", "compact"):
        raise phone_api.Refusal(400, "bad_request", "action must be stats or compact.")
    require("compact")
    out = await a0_route("plugins._chat_compaction.api.compact_chat", "CompactChat",
                         {"context": ctx.id, "action": action})
    if not out.get("ok"):
        raise phone_api.Refusal(409, "too_small", str(out.get("message") or "Not enough content to compact."))
    if action == "stats":
        s = out.get("stats") or {}
        return {"ok": True, "stats": {"message_count": int(s.get("message_count") or 0),
                                      "token_count": int(s.get("token_count") or 0),
                                      "model_name": str(s.get("model_name") or "")}, "started": False}
    return {"ok": True, "stats": None, "started": True}
