from helpers.extension import Extension
from usr.plugins.a0_pocket.helpers import setup


class A0PocketSetup(Extension):
    """Runs at framework startup. Re-ensures the plugin's data folder on every boot."""

    def execute(self, **kwargs):
        setup.ensure()
