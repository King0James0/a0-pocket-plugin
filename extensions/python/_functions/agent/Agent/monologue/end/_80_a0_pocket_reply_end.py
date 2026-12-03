"""A0 Pocket: the END of a top-agent monologue with a result -> one what-is-new row per phone.
A scheduled run (marked by the start hook) -> `task_result`; a reply in a listed chat -> `reply`.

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
            from usr.plugins.a0_pocket.helpers import chats, inbox

            ctx = agent.context
            run_key = ctx.get_data(inbox.RUN_KEY)
            if run_key:
                ctx.set_data(inbox.RUN_KEY, None)
                await asyncio.to_thread(inbox.run_ended, run_key, result)
            elif chats.is_listed(ctx):
                await asyncio.to_thread(inbox.reply_ended, ctx.id, ctx.name or "", ctx.log.guid,
                                        len(ctx.log.logs) - 1, result)
        except Exception as e:
            from helpers.print_style import PrintStyle
            PrintStyle.error(f"[a0_pocket] reply-end hook: {type(e).__name__}: {e}")
