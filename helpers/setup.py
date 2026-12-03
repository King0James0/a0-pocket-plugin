"""Plugin setup helpers (run in the Agent Zero framework runtime, /opt/venv-a0).

Every entry point is best-effort: log and return rather than raise, so a setup failure can never
block Agent Zero's startup.
"""

from __future__ import annotations

import shutil

PLUGIN_NAME = "a0_pocket"
DATA_DIR_NAME = "a0_pocket"


def _log(msg: str) -> None:
    try:
        from helpers.print_style import PrintStyle

        PrintStyle(font_color="cyan").print(f"[{PLUGIN_NAME}] {msg}")
    except Exception:
        print(f"[{PLUGIN_NAME}] {msg}")


def data_dir() -> str:
    """The user's data (paired phones, what-is-new rows, uploads). OUTSIDE the plugin folder, so it
    survives an uninstall and a reinstall."""
    from helpers import files

    return files.get_abs_path("usr", DATA_DIR_NAME)


def _delete_data_on_uninstall() -> bool:
    try:
        from helpers import plugins

        config = plugins.get_plugin_config(PLUGIN_NAME) or {}
        return config.get("delete_data_on_uninstall") is True
    except Exception as e:
        _log(f"could not read the plugin config, keeping the data: {e}")
        return False


def ensure() -> None:
    """Idempotent. Runs on every boot and on install."""
    try:
        import os

        os.makedirs(data_dir(), mode=0o700, exist_ok=True)
    except Exception as e:
        _log(f"could not make the data folder: {e}")


def cleanup() -> None:
    """Runs on uninstall. The data folder stays unless the user turned on
    `delete_data_on_uninstall`."""
    try:
        if not _delete_data_on_uninstall():
            _log("uninstall: the data folder is kept (delete_data_on_uninstall is off)")
            return
        shutil.rmtree(data_dir(), ignore_errors=True)
        _log("uninstall: the data folder was removed (delete_data_on_uninstall is on)")
    except Exception as e:
        _log(f"uninstall cleanup failed: {e}")
