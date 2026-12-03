from usr.plugins.a0_pocket.helpers import chats, phone_api


class AttachmentGet(phone_api.PhoneHandler):
    """GET /api/plugins/a0_pocket/v1/attachment_get ?context_id&name — keyed. One file of this chat's
    attachment folder. A name outside the folder is 403 path_forbidden (decided BEFORE existence);
    a missing file inside it is 404 not_found."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["GET"]

    async def process(self, input: dict, request):
        from flask import send_file

        ctx = chats.get_only(input.get("context_id"))
        verdict, path = chats.resolve_attachment(ctx.id, input.get("name", ""))
        if verdict == "forbidden":
            raise chats.BadInput("path_forbidden", "This name is not a file of this chat.", status=403)
        if verdict == "missing":
            raise chats.BadInput("not_found", "File no longer available on the server.", status=404)
        response = send_file(str(path), mimetype=chats.safe_mimetype(path), as_attachment=False,
                             download_name=chats.shown_name(path.name))
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response
