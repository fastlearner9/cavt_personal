from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import document_access_condition, get_current_user
from app.database import get_db
from app.models import Chunk, Document, User
from app.schemas import DocumentChunkResponse


router = APIRouter(prefix="/chunks", tags=["chunks"])


@router.get("/{chunk_id}", response_model=DocumentChunkResponse)
def get_chunk(
    chunk_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DocumentChunkResponse:
    chunk = db.scalar(
        select(Chunk)
        .join(Document, Document.id == Chunk.document_id)
        .where(
            Chunk.id == chunk_id,
            document_access_condition(current_user.id, "read"),
        )
    )
    if chunk is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not Found",
        )
    return DocumentChunkResponse(
        chunk_id=chunk.id,
        document_id=chunk.document_id,
        page_number=chunk.page_number,
        text=chunk.original_text,
    )
