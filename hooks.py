"""Framework runtime hooks (run in the Agent Zero framework runtime), called by the plugin installer/uninstaller."""


def install():
    """Called once after the plugin is placed."""
    from usr.plugins.a0_pocket.helpers import setup

    setup.ensure()


def uninstall():
    """Called before the plugin dir is deleted. Keeps the user's data unless they opted out."""
    from usr.plugins.a0_pocket.helpers import setup

    setup.cleanup()
