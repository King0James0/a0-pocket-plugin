"""A0 Pocket: the END of a scheduled run's top-agent monologue with a result -> one `task_result`
row per phone. A chat reply makes no row (plugin 0.2.0; James, 2026-12-04: only real alerts).

Core's own `_20_update_scheduler_task.py` sits in this folder; `_80_` runs after it. This fires
BEFORE the scheduler writes the task's new state, so the row holds the result this hook saw (plan
F3). A cancelled run never gets here (CancelledError skips the end point); an error has `exception`
set and is skipped too: both are closed later by helpers/inbox.py resolve_runs.
"""

import asyncio

from helpers.extension import Extension


class A0PocketReplyEnd(Extension):
    async def execute(self, data: dict = None, **kwargs):
        try:
            agent = self.agent
            if not agent or agent.number != 0 or not isinstance(data, dict):   # the top agent only
                return
            result = data.get("result")
            if data.get("exception") is not None or not isinstance(result, str):
                return
            from usr.plugins.a0_pocket.helpers import inbox

            ctx = agent.context
            run_key = ctx.get_data(inbox.RUN_KEY)
            if run_key:
                ctx.set_data(inbox.RUN_KEY, None)
                await asyncio.to_thread(inbox.run_ended, run_key, result)
        except Exception as e:
            from helpers.print_style import PrintStyle
            PrintStyle.error(f"[a0_pocket] reply-end hook: {type(e).__name__}: {e}")
