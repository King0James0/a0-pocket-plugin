from usr.plugins.a0_pocket.helpers import chats, phone_api

MAX_BYTES = 500 * 1024 * 1024       # James, 2026-12-04: a phone video (1080p is about 2.5 MB a second)


class AttachmentUpload(phone_api.PhoneHandler):
    """POST /api/plugins/a0_pocket/v1/attachment_upload ?context_id&filename — keyed. The BODY is the
    file's bytes (Content-Type application/octet-stream), not a multipart form, streamed to disk
    with a hard cap (helpers/file_transfers.py write_stream_atomic); a file over the cap leaves
    nothing behind. The body needs a Content-Length: Agent Zero hands a route an EMPTY stream for
    a chunked body (measured in Stage 2), which would save an empty file."""

    streams_body = True
    max_body = MAX_BYTES

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["POST"]

    async def process(self, input: dict, request) -> dict:
        from helpers.file_transfers import FileLimitExceeded, write_stream_atomic
        from werkzeug.exceptions import BadRequest

        ctx = chats.get_only(input.get("context_id"))
        if not request.content_length:
            raise chats.BadInput("length_required",
                                 "Send the file with a Content-Length header (not chunked, not empty).",
                                 status=411)
        name = chats.new_attachment_name(input.get("filename", ""))
        if not name:
            raise chats.BadInput("bad_request", "Send the file's name in ?filename=.")
        target = chats.attach_dir(ctx.id) / name
        try:
            receipt = write_stream_atomic(request.stream, str(target), max_bytes=MAX_BYTES)
        except FileLimitExceeded:
            raise chats.BadInput("body_too_large", "The file is larger than 500 MB.", status=413)
        except BadRequest:
            # Werkzeug's ClientDisconnected: the phone sent less than its Content-Length. The
            # partial file is already gone (write_stream_atomic removes it in its finally).
            raise chats.BadInput("bad_request", "The upload ended early. Send the file again.")
        return {"ok": True, "context_id": ctx.id, "name": name, "size": receipt["size"],
                "sha256": receipt["sha256"]}
