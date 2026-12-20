"""0.3.0 door checks (plan item B5p, house rule 20): Agent Zero's projects through projects_list,
project_create, chat_create's `project` and chats_list's `project`, each checked against Agent Zero's
OWN view (its `projects` route and its `poll` snapshot), in both directions. Called from
door_gate.run_checks after menu_checks, with the door_gate module as `door`. Needs phone D.
Every refusal has a CONTROL that is served.
"""

from __future__ import annotations

from menu_checks import _toggle

PROJECTS = "/api/projects"


def project_checks(base: str, name: str, web, keys: dict, door) -> None:
    record, phone, err_code = door.record, door.phone, door.err_code
    key = keys.get("D", "")
    if not key:
        record("projects: phone D is left from the earlier checks", False, str(list(keys)))
        return

    def a0_projects() -> dict:
        s, b = web.api(PROJECTS, {"action": "list"})
        return {p.get("name"): p for p in (b.get("data") or [])} if s == 200 and isinstance(b, dict) else {}

    def a0_chat_project(cid: str):
        s, b = web.api("/api/poll", {"log_from": 0, "context": None})
        ctxs = b.get("contexts", []) if isinstance(b, dict) else []
        return next((c.get("project") for c in ctxs if c.get("id") == cid), "missing")

    def phone_chat(cid: str, contract: str = "1.2") -> dict:
        s, b = phone(base, "GET", "/chats_list", contract=contract, key=key)
        return next((c for c in (b.get("chats", []) if isinstance(b, dict) else []) if c.get("id") == cid), {})

    # web page -> phone: a project made in Agent Zero's web page is in projects_list
    s0, b0 = web.api(PROJECTS, {"action": "create", "project": {
        "name": "door_web", "title": "Door web", "description": "made in the web page", "color": "#3a86ff",
        "instructions": "", "include_agents_md": True, "git_url": ""}})
    s, b = phone(base, "GET", "/projects_list", key=key)
    listed = {p.get("name"): p for p in (b.get("projects", []) if isinstance(b, dict) else [])}
    record("B5p projects_list: a project made in the web page is listed with its title, description and colour",
           s0 == 200 and s == 200 and listed.get("door_web") == {"name": "door_web", "title": "Door web",
                                                                 "description": "made in the web page", "color": "#3a86ff"},
           f"{s0} {s} {str(listed.get('door_web'))[:160]}")

    # phone -> web page: project_create makes it in Agent Zero
    s, b = phone(base, "POST", "/project_create", key=key,
                 body={"title": "Door phone", "description": "made on the phone", "color": "#06d6a0"})
    made = (b.get("project") or {}) if isinstance(b, dict) else {}
    a0 = a0_projects().get("door_phone") or {}
    record("B5p project_create: Agent Zero's own list has it with the title, description and colour sent",
           s == 200 and made.get("name") == "door_phone" and a0.get("title") == "Door phone"
           and a0.get("description") == "made on the phone" and a0.get("color") == "#06d6a0",
           f"{s} {made} a0={a0}")
    s, b = phone(base, "POST", "/project_create", key=key, body={"title": "Door phone", "description": "the second"})
    again = (b.get("project") or {}) if isinstance(b, dict) else {}
    first = a0_projects().get("door_phone") or {}
    record("B5p project_create: the same title again gets door_phone_2 and the first project is unchanged",
           s == 200 and again.get("name") == "door_phone_2" and first.get("description") == "made on the phone",
           f"{s} {again} first={first}")
    bad = [phone(base, "POST", "/project_create", key=key, body=body)
           for body in ({"title": " "}, {"title": "x", "color": "blue"}, {"title": "x", "description": "d" * 2001})]
    record("B5p project_create: an empty title, a colour that is not #rrggbb and a long description are "
           "400 bad_request (CONTROL above: a good one is made)",
           all(st == 400 and err_code(bd) == "bad_request" for st, bd in bad), str([st for st, _ in bad]))

    # phone -> web page: a chat started in a project is in it for Agent Zero
    s, b = phone(base, "POST", "/chat_create", key=key, body={"project": "door_phone"})
    cid = ((b.get("chat") or {}).get("id", "")) if isinstance(b, dict) else ""
    a0p = a0_chat_project(cid) if cid else "missing"
    mine = phone_chat(cid).get("project") if cid else None
    record("B5p chat_create in a project: Agent Zero's own snapshot has the chat in it, and chats_list says so",
           s == 200 and isinstance(a0p, dict) and a0p.get("name") == "door_phone"
           and mine == {"name": "door_phone", "title": "Door phone", "color": "#06d6a0"},
           f"{s} {cid} a0={a0p} phone={mine}")
    before = len(phone(base, "GET", "/chats_list", key=key)[1].get("chats", []))
    s, b = phone(base, "POST", "/chat_create", key=key, body={"project": "no_such_project"})
    after = len(phone(base, "GET", "/chats_list", key=key)[1].get("chats", []))
    record("B5p chat_create: an unknown project is 404 project_not_found and makes no chat",
           s == 404 and err_code(b) == "project_not_found" and after == before, f"{s} {err_code(b)} {before}->{after}")

    # web page -> phone: a chat put in a project in the web page carries it in chats_list
    web_cid = "pj" + door.secrets.token_hex(4)
    web.api("/api/chat_create", {"new_context": web_cid})
    plain = phone_chat(web_cid)
    sa, _ = web.api(PROJECTS, {"action": "activate", "context_id": web_cid, "name": "door_web"})
    moved = phone_chat(web_cid)
    record("B5p chats_list: a chat put in a project in the web page carries it (CONTROL: before, null)",
           bool(plain) and plain.get("project") is None and sa == 200
           and moved.get("project") == {"name": "door_web", "title": "Door web", "color": "#3a86ff"},
           f"before={plain.get('project', 'missing')} {sa} after={moved.get('project', 'missing')}")
    old = phone_chat(web_cid, contract="1.1")
    record("B5p contract: an app on 1.1 still gets chats_list (the new field is extra) and health",
           bool(old) and phone(base, "GET", "/health", contract="1.1")[0] == 200, f"{str(old)[:120]}")

    # house rule 20: _sidebar_folders off -> the folders say so; CONTROL: on again, they work
    off = _toggle(web, "_sidebar_folders", False)
    s1, b1 = phone(base, "GET", "/projects_list", key=key)
    s2, b2 = phone(base, "POST", "/project_create", key=key, body={"title": "Door off"})
    _, info = phone(base, "GET", f"/chat_info?context_id={web_cid}", key=key)
    still = phone_chat(web_cid).get("project")
    s3, b3 = phone(base, "POST", "/chat_create", key=key, body={"project": "door_web"})
    on = _toggle(web, "_sidebar_folders", True)
    s4, _ = phone(base, "GET", "/projects_list", key=key)
    msg = str(((b1.get("error") or {}) if isinstance(b1, dict) else {}).get("message", ""))
    record("rule 20: _sidebar_folders off -> projects_list and project_create are 409 feature_unavailable "
           "naming it, chat_info names folders, chats_list and chat_create in a project still work "
           "(CONTROL: on again, projects_list works)",
           off == 200 and s1 == 409 and err_code(b1) == "feature_unavailable" and "_sidebar_folders" in msg
           and (b1.get("error") or {}).get("feature") == "folders" and s2 == 409
           and err_code(b2) == "feature_unavailable" and "folders" in (info.get("unavailable") or {})
           and isinstance(still, dict) and still.get("name") == "door_web" and s3 == 200
           and "Door off" not in str(a0_projects()) and on == 200 and s4 == 200,
           f"{off} {s1} {msg[:100]} {s2} {str(info.get('unavailable'))[:80]} still={still} {s3} {on} {s4}")
