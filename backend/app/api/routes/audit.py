from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.auth import document_access_condition, get_current_user, require_roles
from app.database import get_db
from app.models import AuditEvent, Document, FilingPreview, User
from app.schemas import AuditEventResponse


router = APIRouter(prefix="/audit", tags=["audit"])

VISIBLE_DETAIL_KEYS = {
    "chunk_count",
    "page_count",
    "revision",
    "status",
    "version",
}


@router.get("", response_model=list[AuditEventResponse])
def list_audit_events(
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("reviewer")),
) -> list[AuditEventResponse]:
    authorized_document_event = exists(
        select(Document.id).where(
            Document.id == AuditEvent.resource_id,
            document_access_condition(current_user.id, "read"),
        )
    )
    assigned_preview_event = exists(
        select(FilingPreview.id).where(
            FilingPreview.id == AuditEvent.resource_id,
            FilingPreview.reviewer_id == current_user.id,
            exists(
                select(Document.id).where(
                    Document.id == FilingPreview.document_id,
                    document_access_condition(current_user.id, "read"),
                )
            ),
        )
    )
    rows = db.execute(
        select(AuditEvent, User.username)
        .outerjoin(User, User.id == AuditEvent.actor_id)
        .where(
            or_(
                (
                    (AuditEvent.resource_type == "document")
                    & authorized_document_event
                ),
                (
                    (AuditEvent.resource_type == "filing-preview")
                    & assigned_preview_event
                ),
            )
        )
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(limit)
    ).all()
    events = []
    for event, actor_username in rows:
        details: dict[str, Any] = {
            key: value
            for key, value in event.details.items()
            if key in VISIBLE_DETAIL_KEYS
        }
        events.append(
            AuditEventResponse(
                id=event.id,
                action=event.action,
                resource_type=event.resource_type,
                resource_id=event.resource_id,
                actor_username=actor_username,
                created_at=event.created_at,
                details=details,
            )
        )
    return events
