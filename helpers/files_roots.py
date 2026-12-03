"""The folders the phone may download from (plan P2b, HR11). Read from Agent Zero on EVERY call,
never fixed text: the work folder setting, the projects folder, and this plugin's attachment folder.

Inside/outside is decided on the RESOLVED path (realpath: symlinks followed, `..` removed) BEFORE
existence, so a caller cannot learn which files outside the roots exist (403 either way).
Core's own download (api/download_work_dir_file.py) is NOT a model: it serves the whole file system
to the logged-in web user, and helpers/files.py is_in_dir uses abspath, which does not follow symlinks.
"""

from __future__ import annotations

import os

from usr.plugins.a0_pocket.helpers import setup


def roots() -> list[str]:
    from helpers import files, projects
    from helpers.settings import get_settings

    work = str(get_settings().get("workdir_path") or "") or files.get_abs_path_dockerized("usr/workdir")
    found = [work, files.get_abs_path(projects.PROJECTS_PARENT_DIR), os.path.join(setup.data_dir(), "attachments")]
    data = os.path.realpath(setup.data_dir())
    out = []
    for r in found:
        real = os.path.realpath(r)
        # A work folder set to "/" (or to any parent of this plugin's data) would open everything,
        # pocket.db with the key hashes too: such a root is dropped.
        if real == os.path.sep or os.path.commonpath([real, data]) == real:
            continue
        out.append(real)
    return out


def check(raw: str) -> tuple[str, str]:
    """('ok', real) | ('outside', '') | ('missing', '')."""
    raw = str(raw or "")
    if not raw or "\x00" in raw:
        return "outside", ""
    allowed = roots()
    if not allowed:
        return "outside", ""
    real = os.path.realpath(raw if os.path.isabs(raw) else os.path.join(allowed[0], raw))
    if not any(os.path.commonpath([real, r]) == r for r in allowed):
        return "outside", ""
    if not os.path.isfile(real):
        return "missing", ""
    return "ok", real
