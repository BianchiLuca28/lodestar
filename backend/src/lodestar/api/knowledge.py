"""GET /api/knowledge: the files of knowledge/ and what the index holds of each (#185)."""

import datetime as dt

from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


class KnowledgeFileOut(BaseModel):
    path: str  # relative to knowledge/
    pages: int | None  # None: Markdown, or not read yet
    unread_pages: int  # scanned pages waiting for an OCR model
    chunks: int
    error: str | None  # unreadable · no_text
    indexed_at: dt.datetime | None  # None: not indexed yet
    pending: bool  # new or changed: indexed at the next run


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
            )
            for f in files
        ],
    )
