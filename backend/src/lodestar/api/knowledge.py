"""GET /api/knowledge: the files of knowledge/ and what the index holds of each (#185);
GET /api/knowledge/file: one of them, opened from a citation on the Chat page (#189)."""

import datetime as dt

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from lodestar.adapters.db.knowledge_index import knowledge_files
from lodestar.domain.errors import NotFound

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


class KnowledgeFileOut(BaseModel):
    path: str  # relative to knowledge/
    pages: int | None  # None: Markdown, or not read yet
    unread_pages: int  # scanned pages waiting for an OCR model
    chunks: int
    error: str | None  # unreadable · no_text · failed
    indexed_at: dt.datetime | None  # None: not indexed yet
    pending: bool  # new or changed: indexed at the next run
    failure: str | None  # failed (#260): the error, as the model or reader gave it
    retry_at: dt.datetime | None  # failed: the next try


class KnowledgeOut(BaseModel):
    folder_found: bool
    ocr_available: bool  # models.vision set: scanned pages can be read
    files: list[KnowledgeFileOut]


@router.get("")
def list_knowledge(request: Request) -> KnowledgeOut:
    folder = request.app.state.settings.knowledge_dir
    files = request.app.state.knowledge.files(folder)
    return KnowledgeOut(
        folder_found=folder.is_dir(),
        ocr_available=request.app.state.vision is not None,
        files=[
            KnowledgeFileOut(
                path=f.path,
                pages=f.pages,
                unread_pages=f.unread_pages,
                chunks=f.chunks,
                error=f.error,
                indexed_at=f.indexed_at,
                pending=f.pending,
                failure=f.failure,
                retry_at=f.retry_at,
            )
            for f in files
        ],
    )


@router.get("/file", response_class=FileResponse)
def knowledge_file(path: str, request: Request) -> FileResponse:
    """A course file, shown in the browser. Only the files the index reads are served: the path
    must be one of them by name, so nothing else on disk can be reached."""
    file = knowledge_files(request.app.state.settings.knowledge_dir).get(path)
    if file is None:
        raise NotFound(f"knowledge file {path!r} not found")
    pdf = file.suffix.lower() == ".pdf"
    return FileResponse(
        file,
        media_type="application/pdf" if pdf else "text/plain; charset=utf-8",
        content_disposition_type="inline",
        filename=file.name,
    )
