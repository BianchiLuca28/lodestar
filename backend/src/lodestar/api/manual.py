"""GET /api/manual/file: a page of Lodestar's manual, opened from a chat citation (#194).

Only the pages the manual index reads are served, by name: nothing else on disk can be reached.
They are served as plain text, from the copy this install ships, so they match its version.
"""

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

from lodestar.adapters.db.knowledge_index import knowledge_files
from lodestar.domain.errors import NotFound

router = APIRouter(prefix="/api/manual", tags=["manual"])


@router.get("/file", response_class=FileResponse)
def manual_file(path: str, request: Request) -> FileResponse:
    file = knowledge_files(request.app.state.settings.manual_dir).get(path)
    if file is None or file.suffix.lower() != ".md":
        raise NotFound(f"manual page {path!r} not found")
    return FileResponse(
        file,
        media_type="text/plain; charset=utf-8",
        content_disposition_type="inline",
        filename=file.name,
    )
