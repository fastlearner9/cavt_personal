from fastapi import APIRouter, Depends
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.auth import document_access_condition, get_current_user
from app.database import get_db
from app.models import Document, User
from app.schemas import FollowUpResponse


router = APIRouter(prefix="/followups", tags=["follow-ups"])


@router.get("", response_model=list[FollowUpResponse])
def list_followups(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[FollowUpResponse]:
    documents = db.scalars(
        select(Document)
        .where(
            Document.reply_required.is_(True),
            Document.replied_by_id.is_(None),
            or_(
                Document.ingestion_status == "success",
                Document.ingestion_status.is_(None),
            ),
            document_access_condition(current_user.id, "read"),
        )
        .order_by(Document.due_date, Document.id)
    )
    return [
        FollowUpResponse(
            document_id=document.id,
            reference=document.reference,
            title=document.title,
            due_date=document.due_date,
        )
        for document in documents
    ]
