from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models import AuditEvent, User
from app.services.audit import record_audit_event


@pytest.fixture
def audit_session_factory(
    tmp_path: Path,
) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(f"sqlite:///{tmp_path}/audit-test.sqlite")
    User.__table__.create(engine)
    AuditEvent.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    try:
        yield factory
    finally:
        engine.dispose()


def create_actor(session_factory: sessionmaker[Session]) -> int:
    with session_factory.begin() as session:
        actor = User(username="audit-test-actor", password_hash="unused-test-hash")
        session.add(actor)
        session.flush()
        return actor.id


def test_record_audit_event_adds_instance_to_supplied_session(
    audit_session_factory: sessionmaker[Session],
) -> None:
    with audit_session_factory() as session:
        event = record_audit_event(
            session=session,
            actor_id=None,
            action="test-action",
            resource_type="test-resource",
            resource_id=42,
        )

        assert event in session.new
        assert event.action == "test-action"
        assert event.resource_type == "test-resource"
        assert event.resource_id == 42
        assert event.details == {}


def test_record_audit_event_stores_actor_and_resource_fields(
    audit_session_factory: sessionmaker[Session],
) -> None:
    actor_id = create_actor(audit_session_factory)

    with audit_session_factory.begin() as session:
        event = record_audit_event(
            session=session,
            actor_id=actor_id,
            action="test-action",
            resource_type="test-resource",
            resource_id=42,
        )
        session.flush()
        event_id = event.id

    with audit_session_factory() as session:
        stored_event = session.get(AuditEvent, event_id)

    assert stored_event is not None
    assert stored_event.actor_id == actor_id
    assert stored_event.action == "test-action"
    assert stored_event.resource_type == "test-resource"
    assert stored_event.resource_id == 42


def test_record_audit_event_stores_details(
    audit_session_factory: sessionmaker[Session],
) -> None:
    details = {"revision": 3, "status": "pending"}

    with audit_session_factory.begin() as session:
        event = record_audit_event(
            session=session,
            actor_id=None,
            action="test-action",
            resource_type="test-resource",
            resource_id=42,
            details=details,
        )
        session.flush()
        event_id = event.id

    with audit_session_factory() as session:
        stored_event = session.get(AuditEvent, event_id)

    assert stored_event is not None
    assert stored_event.details == details


def test_record_audit_event_allows_null_actor(
    audit_session_factory: sessionmaker[Session],
) -> None:
    with audit_session_factory.begin() as session:
        event = record_audit_event(
            session=session,
            actor_id=None,
            action="test-action",
            resource_type="system-resource",
            resource_id=42,
        )
        session.flush()
        event_id = event.id

    with audit_session_factory() as session:
        stored_event = session.get(AuditEvent, event_id)

    assert stored_event is not None
    assert stored_event.actor_id is None


def test_record_audit_event_does_not_commit_transaction(
    audit_session_factory: sessionmaker[Session],
) -> None:
    with audit_session_factory() as session:
        record_audit_event(
            session=session,
            actor_id=None,
            action="test-action",
            resource_type="test-resource",
            resource_id=42,
        )
        session.flush()

        assert session.in_transaction()
        with audit_session_factory() as other_session:
            count = other_session.scalar(
                select(func.count()).select_from(AuditEvent)
            )
        assert count == 0

        session.rollback()
