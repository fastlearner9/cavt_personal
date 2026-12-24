from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditEvent


def record_audit_event(
    session: Session,
    actor_id: int | None,
    action: str,
    resource_type: str,
    resource_id: int,
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    """Stage an event; callers must provide only non-sensitive details."""
    event = AuditEvent(
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=details if details is not None else {},
    )
    session.add(event)
    return event
