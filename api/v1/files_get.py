import os

from usr.plugins.a0_pocket.helpers import files_roots, phone_api

MAX_BYTES = 500 * 1024 * 1024       # James, 2026-12-04: the same as attachment_upload


class FilesGet(phone_api.PhoneHandler):
    """GET /api/plugins/a0_pocket/v1/files_get ?path — keyed. One file under the folders the phone may
    read (helpers/files_roots.py). Outside them, by `..` or by a symlink: 403 path_forbidden, decided
    BEFORE existence; a missing file inside them: 404 not_found."""

    @classmethod
    def get_methods(cls) -> list[str]:
        return ["GET"]

    async def process(self, input: dict, request):
        from helpers.file_transfers import FileLimitExceeded, stream_file_download

        verdict, real = files_roots.check(input.get("path", ""))
        if verdict == "outside":
            raise phone_api.Refusal(403, "path_forbidden", "This file is outside the folders the phone may read.")
        if verdict == "missing":
            raise phone_api.Refusal(404, "not_found", "File no longer available on the server.")
        try:
            response = stream_file_download(real, download_name=os.path.basename(real), max_bytes=MAX_BYTES)
        except FileLimitExceeded:
            raise phone_api.Refusal(413, "file_too_large", "The file is larger than 500 MB.")
        except (OSError, ValueError):                            # replaced by a symlink or a folder since the check
            raise phone_api.Refusal(403, "path_forbidden", "This file is outside the folders the phone may read.")
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response
