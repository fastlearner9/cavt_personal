from fastapi import APIRouter, Depends
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.auth import document_access_condition, get_current_user
from app.database import get_db
from app.models import Chunk, Document, User
from app.schemas import FollowUpResponse


router = APIRouter(prefix="/followups", tags=["follow-ups"])


@router.get("", response_model=list[FollowUpResponse])
def list_followups(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[FollowUpResponse]:
    rows = db.execute(
        select(Document, Chunk)
        .outerjoin(Chunk, Chunk.document_id == Document.id)
        .where(
            Document.reply_required.is_(True),
            Document.replied_by_id.is_(None),
                Document.kind == "correspondence",
            or_(
                Document.ingestion_status == "success",
                Document.ingestion_status.is_(None),
            ),
            document_access_condition(current_user.id, "read"),
        )
        .order_by(Document.due_date, Document.id, Chunk.page_number, Chunk.chunk_index)
    ).all()
    seen_document_ids: set[int] = set()
    responses = []
    for document, chunk in rows:
        if document.id in seen_document_ids:
            continue
        seen_document_ids.add(document.id)
        evidence = None
        if chunk is not None and chunk.original_text.strip():
            evidence = {
                "id": "c1",
                "document_id": document.source_record_id or document.id,
                "reference": document.reference,
                "page": chunk.page_number,
                "title": document.title,
                "source": (
                    document.source
                    if document.source in {"diwan", "shared"}
                    else None
                ),
                "status": document.status,
                "version": document.version,
                "quote": chunk.original_text,
            }
        responses.append(
            FollowUpResponse(
                document_id=document.id,
                reference=document.reference,
                title=document.title,
                due_date=document.due_date,
                status=document.status,
                uncertain=document.status in {"unknown", "pending"},
                evidence=evidence,
            )
        )
    return responses
