"""0.2.0 door checks (plan items M1-M7, Q1, house rule 20): the open chat's menu and gauge through
chat_info, chat_update and chat_compact, each checked against Agent Zero's OWN view (its routes, its
stores). Called from door_gate.run_checks after bell_checks, with the door_gate module as `door`.
Needs phone D and the stub model. Every refusal has a CONTROL that is served.
"""

from __future__ import annotations

from stage4_checks import _chat_idle, _wait
from stub_model import CHAT_MODEL, STUB_PORT, UTIL_MODEL

PINS = "/api/plugins/_pin_to_top/get_pins"
NAME = "/api/plugins/_chat_naming/chat_name"
OVERRIDE = "/api/plugins/_model_config/model_override"
MODEL_SET = "/api/plugins/_model_config/model_config_set"


def _slot(model: str, ctx_length: int) -> dict:
    return {"provider": "other", "name": model, "api_base": f"http://127.0.0.1:{STUB_PORT}/v1",
            "api_key": "sk-a0pocket-door-stub", "ctx_length": ctx_length, "ctx_history": 0.7, "ctx_input": 0.7,
            "vision": False, "rl_requests": 0, "rl_input": 0, "rl_output": 0, "kwargs": {}}


def _toggle(web, plugin: str, on: bool) -> int:
    return web.api("/api/plugins", {"action": "toggle_plugin", "plugin_name": plugin, "enabled": on})[0]


def menu_checks(base: str, name: str, web, keys: dict, door) -> None:
    record, phone, err_code = door.record, door.phone, door.err_code
    key = keys.get("D", "")
    if not key:
        record("menu: phone D is left from the earlier checks", False, str(list(keys)))
        return
    door.stub_set(name, "fast")
    s, b = phone(base, "POST", "/chat_send", body={"text": "door menu " + "word " * 1200}, key=key)
    cid = b.get("context_id", "") if isinstance(b, dict) else ""
    idle = _wait(lambda: _chat_idle(door, base, key, cid), 90)

    def info() -> dict:
        st, body = phone(base, "GET", f"/chat_info?context_id={cid}", key=key)
        return body if st == 200 and isinstance(body, dict) else {"_status": st, "_body": body}

    i = info()
    profiles = [p.get("name") for p in i.get("agent_profiles", [])]
    preset = i.get("model_preset") or {}
    record("chat_info: tokens, window, profile and preset come from Agent Zero, nothing unavailable",
           bool(idle) and i.get("ok") is True and isinstance(i.get("tokens"), int) and i["tokens"] > 0
           and i.get("context_window") == 128000 and i.get("agent_profile") in profiles
           and preset.get("effective") in preset.get("names", []) and i.get("unavailable") == {}
           and i.get("pinned") is False and i.get("archived") is False,
           f"idle={idle} {str(i)[:300]}")
    s, b = phone(base, "GET", "/chat_info?context_id=nope0000", key=key)
    record("chat_info: an unknown chat is 404 chat_not_found", s == 404 and err_code(b) == "chat_not_found", f"{s}")

    # Q1: the window is Agent Zero's setting, read each time (James: "not hardcoded")
    s1 = web.api(MODEL_SET, {"config": {"chat_model": _slot(CHAT_MODEL, 64000), "utility_model": _slot(UTIL_MODEL, 128000)}})[0]
    after = info().get("context_window")
    s2 = web.api(MODEL_SET, {"config": {"chat_model": _slot(CHAT_MODEL, 128000), "utility_model": _slot(UTIL_MODEL, 128000)}})[0]
    back = info().get("context_window")
    record("Q1: the gauge's window follows Agent Zero's chat model setting (128000 -> 64000 -> 128000)",
           s1 == 200 and s2 == 200 and after == 64000 and back == 128000, f"{s1} {after} {s2} {back}")

    # M1 rename: Agent Zero's own chat_name route reads the new name back
    s, b = phone(base, "POST", "/chat_update", body={"context_id": cid, "name": "Door renamed"}, key=key)
    a0 = web.api(NAME, {"action": "get", "kind": "chat", "item_id": cid})[1]
    record("M1 rename: the new name is Agent Zero's (its chat_name get) and chat_update answers chat_info",
           s == 200 and b.get("name") == "Door renamed" and isinstance(a0, dict) and a0.get("name") == "Door renamed",
           f"{s} {str(b)[:120]} a0={a0}")
    s, b = phone(base, "POST", "/chat_update", body={"context_id": cid, "name": "  "}, key=key)
    s2, b2 = phone(base, "POST", "/chat_update", body={"context_id": cid, "name": "x", "pinned": True}, key=key)
    record("chat_update: an empty name and two changes at once are 400 bad_request (CONTROL above: one name works)",
           s == 400 and err_code(b) == "bad_request" and s2 == 400 and err_code(b2) == "bad_request", f"{s} {s2}")

    # M2 pin: Agent Zero's own pin list holds it; chats_list says pinned
    s, b = phone(base, "POST", "/chat_update", body={"context_id": cid, "pinned": True}, key=key)
    pins = web.api(PINS, {})[1]
    pinned = cid in ((pins.get("pins") or pins).get("chat", {}) if isinstance(pins, dict) else {})
    listed = [c for c in phone(base, "GET", "/chats_list", key=key)[1].get("chats", []) if c.get("id") == cid]
    s2, b2 = phone(base, "POST", "/chat_update", body={"context_id": cid, "pinned": True}, key=key)
    record("M2 pin: Agent Zero's pin list holds the chat, chats_list says pinned, pinning twice keeps it pinned",
           s == 200 and b.get("pinned") is True and pinned and listed and listed[0].get("pinned") is True
           and s2 == 200 and b2.get("pinned") is True, f"{s} a0={pinned} listed={listed[:1]} again={b2.get('pinned')}")
    s, b = phone(base, "POST", "/chat_update", body={"context_id": cid, "pinned": False}, key=key)
    record("M2 unpin: CONTROL it is unpinned again", s == 200 and b.get("pinned") is False, f"{s}")

    # M3 archive: A0 Pocket's list only; the chat stays in Agent Zero
    s, b = phone(base, "POST", "/chat_update", body={"context_id": cid, "archived": True}, key=key)
    listed = [c for c in phone(base, "GET", "/chats_list", key=key)[1].get("chats", []) if c.get("id") == cid]
    still = door.in_container(name, "sh", "-c", f"test -d /a0/usr/chats/{cid} && echo yes").stdout.strip()
    s2, b2 = phone(base, "POST", "/chat_update", body={"context_id": cid, "archived": False}, key=key)
    record("M3 archive: chats_list says archived and the chat stays in Agent Zero (CONTROL: unarchive)",
           s == 200 and b.get("archived") is True and listed and listed[0].get("archived") is True and still == "yes"
           and s2 == 200 and b2.get("archived") is False, f"{s} listed={listed[:1]} in_a0={still} {s2}")

    # M5 agent profile: the chat's own config changes (Agent Zero's agent_profile_set)
    other = next((p for p in profiles if p != i.get("agent_profile")), "")
    s, b = phone(base, "POST", "/chat_update", body={"context_id": cid, "agent_profile": other}, key=key)
    s2, b2 = phone(base, "POST", "/chat_update", body={"context_id": cid, "agent_profile": "no-such-profile"}, key=key)
    record("M5 agent profile: set to another profile; an unknown one is Agent Zero's 404 with its sentence",
           bool(other) and s == 200 and b.get("agent_profile") == other and s2 == 404
           and "not found" in str((b2.get("error") or {}).get("message", "")), f"{other} {s} {s2} {str(b2)[:120]}")
    phone(base, "POST", "/chat_update", body={"context_id": cid, "agent_profile": i.get("agent_profile")}, key=key)

    # M6 model preset: Agent Zero's own override answers it; null goes back to the default
    names = preset.get("names", [])
    pick = next((n for n in names if n != preset.get("effective")), names[0] if names else "")
    s, b = phone(base, "POST", "/chat_update", body={"context_id": cid, "model_preset": pick}, key=key)
    a0 = web.api(OVERRIDE, {"context_id": cid, "action": "get"})[1]
    s2, b2 = phone(base, "POST", "/chat_update", body={"context_id": cid, "model_preset": None}, key=key)
    record("M6 model preset: set -> Agent Zero's override names it; null clears it (CONTROL)",
           bool(pick) and s == 200 and (b.get("model_preset") or {}).get("effective") == pick
           and (b.get("model_preset") or {}).get("chosen_here") is True and isinstance(a0, dict)
           and a0.get("effective_preset") == pick and s2 == 200
           and (b2.get("model_preset") or {}).get("chosen_here") is False,
           f"pick={pick} {s} {str(b.get('model_preset'))[:100]} a0={str(a0)[:100]} {s2}")

    # M4 compact: stats, then compact, then the history has fewer messages. After a compaction the chat is
    # Agent Zero's one summary message, so a second stats is its "Not enough messages" (run S3-door-1).
    def messages() -> int:
        s_, b_ = phone(base, "GET", f"/chat_history?context_id={cid}&limit=200", key=key)
        return len(b_.get("messages", [])) if s_ == 200 and isinstance(b_, dict) else -1

    n_before = messages()
    s, b = phone(base, "POST", "/chat_compact", body={"context_id": cid, "action": "stats"}, key=key)
    before = (b.get("stats") or {}).get("token_count", 0) if isinstance(b, dict) else 0
    s2, b2 = phone(base, "POST", "/chat_compact", body={"context_id": cid, "action": "compact"}, key=key)
    done = _wait(lambda: info().get("running") is False and _chat_idle(door, base, key, cid), 90, 1.0)
    n_after = messages()
    record("M4 compact: stats over 1,000 tokens, compact starts, then the chat has fewer messages",
           s == 200 and before >= 1000 and s2 == 200 and b2.get("started") is True and bool(done)
           and 0 <= n_after < n_before, f"{s} tokens={before} {s2} done={done} messages {n_before}->{n_after}")
    s3, b3 = phone(base, "POST", "/chat_compact", body={"context_id": cid, "action": "stats"}, key=key)
    record("M4 compact: a chat of one message is Agent Zero's own refusal with its sentence",
           s3 == 400 and err_code(b3) == "agent_zero_refused" and "messages" in (b3.get("error") or {}).get("message", ""),
           f"{s3} {str(b3)[:100]}")
    s, b = phone(base, "POST", "/chat_compact", body={"context_id": cid, "action": "explode"}, key=key)
    record("M4 compact: an unknown action is 400 bad_request", s == 400 and err_code(b) == "bad_request", f"{s}")

    # house rule 20: a built-in plugin turned off -> its item says so; CONTROL: on again, it works
    off = _toggle(web, "_chat_compaction", False)
    i_off = info()
    s, b = phone(base, "POST", "/chat_compact", body={"context_id": cid, "action": "stats"}, key=key)
    on = _toggle(web, "_chat_compaction", True)
    i_on = info()
    record("rule 20: _chat_compaction off -> chat_info names it and chat_compact is 409 feature_unavailable "
           "(CONTROL: on again, nothing unavailable)",
           off == 200 and "compact" in i_off.get("unavailable", {}) and "_chat_compaction" in i_off["unavailable"]["compact"]
           and s == 409 and err_code(b) == "feature_unavailable" and on == 200 and i_on.get("unavailable") == {},
           f"{off} {str(i_off.get('unavailable'))[:120]} {s} {err_code(b)} {on} {i_on.get('unavailable')}")

    # deleting a chat forgets its archive mark
    phone(base, "POST", "/chat_update", body={"context_id": cid, "archived": True}, key=key)
    phone(base, "POST", "/chat_delete", body={"context_id": cid}, key=key)
    left = door.sql(name, "SELECT COUNT(*) FROM archived WHERE context_id=?", cid)
    record("chat_delete: the archive mark goes with the chat", left == "[[0]]", left)
