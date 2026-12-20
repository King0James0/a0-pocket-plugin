from usr.plugins.a0_pocket.helpers import folders, phone_api


class ProjectCreate(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/project_create — keyed (1.2): a new Agent Zero project through
    Agent Zero's own project code. 409 feature_unavailable when _sidebar_folders is off."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        project = folders.create(self.thread_lock, input.get("title"), input.get("description"), input.get("color"))
        return {"ok": True, "project": project}
