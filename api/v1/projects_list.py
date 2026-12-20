from usr.plugins.a0_pocket.helpers import folders, phone_api


class ProjectsList(phone_api.PhoneHandler):
    """GET /api/plugins/a0_pocket/v1/projects_list — keyed (1.2): Agent Zero's projects, by name.
    409 feature_unavailable when its built-in plugin _sidebar_folders is off (helpers/folders.py)."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["GET"]

    async def process(self, input: dict, request) -> dict:
        return {"ok": True, "projects": folders.listed()}
