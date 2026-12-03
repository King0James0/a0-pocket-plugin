from usr.plugins.a0_pocket.helpers import auth, phone_api, tasks

NAME_MAX = 200
PROMPT_MAX = 20000


class TaskCreate(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/task_create {name, prompt, system_prompt?, schedule} — keyed. A
    scheduled task with its own chat, in THIS phone's time zone (client_info); Agent Zero's own zone
    is never changed. The task is in Agent Zero's scheduler like one made in the web UI."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        from helpers.task_scheduler import ScheduledTask

        name = str(input.get("name") or "").strip()
        prompt = str(input.get("prompt") or "").strip()
        system_prompt = str(input.get("system_prompt") or "")
        if not name or not prompt or len(name) > NAME_MAX or len(prompt) + len(system_prompt) > PROMPT_MAX:
            raise phone_api.Refusal(400, "bad_request",
                                    f"Send a name (up to {NAME_MAX} characters) and a prompt.")
        schedule = tasks.schedule_from(input.get("schedule"))
        s = await tasks.scheduler()
        task = ScheduledTask.create(name=name, system_prompt=system_prompt, prompt=prompt, schedule=schedule,
                                    timezone=auth.device_tz(self.device["id"]))   # None -> Agent Zero's zone
        await s.add_task(task)                                   # also makes and saves the task's own chat
        return {"ok": True, "task": tasks.to_phone(task)}
