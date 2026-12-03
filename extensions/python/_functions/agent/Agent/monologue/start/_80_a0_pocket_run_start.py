"""A0 Pocket: note the START of a scheduled run, so a run that never reaches its end (cancelled,
failed) still gives one what-is-new row (helpers/inbox.py resolve_runs).

Every top-agent monologue passes here first, so this also CLEARS the mark when the monologue is not
a scheduled run: a chat reply typed later into a task's chat is never taken for a task result.
Runs inside the agent's own loop: fast, SQLite in a thread, never raises.
"""

import asyncio
import time

from helpers.extension import Extension


class A0PocketRunStart(Extension):
    async def execute(self, data: dict = None, **kwargs):
        try:
            agent = self.agent
            if not agent or agent.number != 0:       # the top agent (subordinates are 1 and up)
                return
            from helpers.task_scheduler import TaskScheduler, TaskState
            from usr.plugins.a0_pocket.helpers import inbox

            ctx = agent.context
            scheduler = TaskScheduler._instance      # None: no scheduler yet, so this is no scheduled run
            uuid = ctx.get_data("scheduler_task_uuid")
            task = scheduler.get_task_by_uuid(uuid) if scheduler and uuid else None
            if task is None or task.state != TaskState.RUNNING or task.context_id != ctx.id:
                ctx.set_data(inbox.RUN_KEY, None)
                return
            run_key = f"run:{task.uuid}:{time.time():.6f}"
            ctx.set_data(inbox.RUN_KEY, run_key)
            await asyncio.to_thread(inbox.run_started, run_key, task.uuid, ctx.id, task.name or "Task")
        except Exception as e:
            from helpers.print_style import PrintStyle
            PrintStyle.error(f"[a0_pocket] run-start hook: {type(e).__name__}: {e}")
