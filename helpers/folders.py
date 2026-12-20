"""Agent Zero's projects for the phone's project folders (contract 1.2, plan item B5p).

A project is Agent Zero's own: the list, a new one and a chat started in one all go through Agent Zero's
project code (`helpers/projects.py`, the functions its `api/projects.py` route calls), never around it,
so the web page shows the same. The folder view is Agent Zero's built-in plugin `_sidebar_folders`; when it is turned off or
missing, the phone's folders are unavailable too (house rule 20): `projects_list` and `project_create`
answer 409 `feature_unavailable` and `chat_info` names it. A chat's own project is core data, so
`chats_list` sends it either way.
"""

from __future__ import annotations

import re
import unicodedata

from usr.plugins.a0_pocket.helpers import menu, phone_api

TITLE_MAX = 200
DESCRIPTION_MAX = 2000
COLOR = re.compile(r"#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?")


def of_chat(ctx) -> dict | None:
    """The chat's project as Agent Zero's web page shows it ({name, title, color}), or None."""
    p = ctx.get_output_data("project")
    if not isinstance(p, dict) or not p.get("name"):
        return None
    return {"name": str(p["name"]), "title": str(p.get("title") or p["name"]), "color": str(p.get("color") or "")}


def listed() -> list[dict]:
    from helpers import projects

    menu.require("folders")
    return [{k: str(p.get(k) or "") for k in ("name", "title", "description", "color")}
            for p in projects.get_active_projects_list() or []]


def folder_name(title: str) -> str:
    """The web page's rule for a new project's folder name (projects-store.js `_toFolderName`)."""
    s = unicodedata.normalize("NFD", title)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9\s-]", "_", s)
    s = re.sub(r"\s+", "_", s)
    s = re.sub(r"_{2,}", "_", s)
    return s.strip("-").strip("_") or "project"


def create(lock, title, description, color) -> dict:
    """A new project through Agent Zero's own project code, the same three steps as its `projects`
    route's create (api/projects.py). A free folder name is chosen first, under the lock: Agent Zero's
    create given a name in use writes the new header into the OLD project (2.16)."""
    import os

    from helpers import projects

    menu.require("folders")
    if not isinstance(title, str) or not title.strip() or len(title) > TITLE_MAX:
        raise phone_api.Refusal(400, "bad_request", f"title must be text of 1 to {TITLE_MAX} characters.")
    description = "" if description is None else description
    if not isinstance(description, str) or len(description) > DESCRIPTION_MAX:
        raise phone_api.Refusal(400, "bad_request", f"description must be text of at most {DESCRIPTION_MAX} characters.")
    color = "" if color is None else color
    if not isinstance(color, str) or (color and not COLOR.fullmatch(color)):
        raise phone_api.Refusal(400, "bad_request", "color must be empty or a colour such as #3a86ff.")
    with lock:
        base = folder_name(title.strip())
        name, n = base, 2
        while os.path.exists(projects.get_project_folder(name)):
            name, n = f"{base}_{n}", n + 1
        projects.validate_project_name(name)
        project = {"name": name, "title": title.strip(), "description": description, "color": color,
                   "instructions": "", "include_agents_md": True, "git_url": ""}
        try:
            name = projects.create_project(name, projects.BasicProjectData(**project))
            data = projects.load_edit_project_data(name)
        except Exception as e:
            raise phone_api.Refusal(400, "agent_zero_refused", str(e) or "Agent Zero refused this.")
    return {k: str(data.get(k) or "") for k in ("name", "title", "description", "color")}


def check_project(name) -> str:
    """A project name a chat may start in, or 404 project_not_found."""
    from helpers import projects

    try:
        name = projects.validate_project_name(name if isinstance(name, str) else "")
        projects.load_basic_project_data(name)
    except (ValueError, FileNotFoundError, OSError):
        raise phone_api.Refusal(404, "project_not_found", "This project does not exist on the server.")
    return name
