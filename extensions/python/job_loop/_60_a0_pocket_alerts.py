"""A0 Pocket: every job-loop tick (60 s), copy Agent Zero's new bell items into every phone's
what-is-new list, so an alert that comes while no phone is connected waits there (helpers/inbox.py
sync_alerts). A connected phone gets it sooner, from its socket's watch."""

import asyncio

from helpers.extension import Extension


class A0PocketAlerts(Extension):
    async def execute(self, data: dict = None, **kwargs):
        try:
            from usr.plugins.a0_pocket.helpers import inbox

            await asyncio.to_thread(inbox.sync_alerts)
        except Exception as e:
            from helpers.print_style import PrintStyle
            PrintStyle.error(f"[a0_pocket] alerts tick: {type(e).__name__}: {e}")
