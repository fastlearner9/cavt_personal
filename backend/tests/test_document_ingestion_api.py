from collections.abc import Iterator
from functools import partial
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.ai import MockAIIngestionAdapter
from app.api.routes.documents import (
    get_document_ingestion_service,
    router as documents_router,
)
from app.auth import create_access_token
from app.config import settings
from app.database import get_db
from app.models import (
    AuditEvent,
    Chunk,
    Document,
    DocumentACL,
    DocumentPage,
    Role,
    User,
    user_roles,
)
from app.schemas import DocumentMetadata, IngestionResult
from app.services.fixtures import resolve_fixture_file
from app.services.ingestion import DocumentIngestionService
from app.services.ingestion_persistence import (
    DocumentIngestionPersistenceService,
    DuplicateDocumentIdentityError,
)


@pytest.fixture
def ingestion_api(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[
    tuple[TestClient, sessionmaker[Session], Path, FastAPI]
]:
    monkeypatch.setattr(
        settings,
        "jwt_secret_key",
        SecretStr("isolated-ingestion-api-test-signing-key"),
    )
    fixture_root = tmp_path / "fixtures"
    for source in ("diwan", "shared"):
        (fixture_root / source).mkdir(parents=True)
    (fixture_root / "shared" / "sample.pdf").write_bytes(b"fixture")

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    for table in (
        User.__table__,
        Role.__table__,
        user_roles,
        Document.__table__,
        DocumentPage.__table__,
        Chunk.__table__,
        DocumentACL.__table__,
        AuditEvent.__table__,
    ):
        table.create(engine)
    factory = sessionmaker(bind=engine)

    def override_get_db() -> Iterator[Session]:
        with factory() as session:
            yield session

    app = FastAPI()
    app.include_router(documents_router, prefix="/api")
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_document_ingestion_service] = lambda: (
        make_ingestion_service(factory, fixture_root)
    )

    try:
        with TestClient(app) as client:
            yield client, factory, fixture_root, app
    finally:
        engine.dispose()


def make_ingestion_service(
    factory: sessionmaker[Session],
    fixture_root: Path,
    adapter=None,
    persistence_service: DocumentIngestionPersistenceService | None = None,
) -> DocumentIngestionService:
    return DocumentIngestionService(
        adapter=adapter if adapter is not None else MockAIIngestionAdapter(),
        persistence_service=(
            persistence_service
            if persistence_service is not None
            else DocumentIngestionPersistenceService(factory)
        ),
        fixture_resolver=partial(
            resolve_fixture_file,
            fixture_root=fixture_root,
        ),
    )


def create_user(
    factory: sessionmaker[Session],
    username: str,
    role_name: str | None = None,
) -> int:
    with factory.begin() as session:
        user = User(username=username, password_hash="test-hash")
        if role_name is not None:
            role = session.scalar(select(Role).where(Role.name == role_name))
            if role is None:
                role = Role(name=role_name)
            user.roles.append(role)
        session.add(user)
        session.flush()
        return user.id


def auth_headers(user_id: int) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {create_access_token(user_id)}",
    }


def valid_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "id": "record-1",
        "version": "1",
        "source": "shared",
        "title": "Test document",
        "document_type": "letter",
        "file_ref": "sample",
    }
    payload.update(overrides)
    return payload


def test_ingestion_endpoint_requires_authentication(
    ingestion_api: tuple[TestClient, sessionmaker[Session], Path, FastAPI],
) -> None:
    client, _, _, _ = ingestion_api

    response = client.post("/api/documents/ingest", json=valid_payload())

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("role_name", ["reviewer", None])
def test_ingestion_endpoint_requires_staff_role(
    ingestion_api: tuple[TestClient, sessionmaker[Session], Path, FastAPI],
    role_name: str | None,
) -> None:
    client, factory, _, _ = ingestion_api
    user_id = create_user(factory, f"user-{role_name}", role_name)

    response = client.post(
        "/api/documents/ingest",
        headers=auth_headers(user_id),
        json=valid_payload(),
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "Insufficient permissions"}


def test_staff_can_ingest_fixture_and_receives_summary(
    ingestion_api: tuple[TestClient, sessionmaker[Session], Path, FastAPI],
) -> None:
    client, factory, _, _ = ingestion_api
    user_id = create_user(factory, "staff-user", "staff")

    response = client.post(
        "/api/documents/ingest",
        headers=auth_headers(user_id),
        json=valid_payload(),
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "document_id",
        "status",
        "page_count",
        "chunk_count",
        "warnings",
    }
    assert body["status"] == "partial"
    assert body["page_count"] == 1
    assert body["chunk_count"] == 1
    assert body["warnings"]
    with factory() as session:
        document = session.get(Document, body["document_id"])
        audit = session.scalar(select(AuditEvent))
        acl_count = session.scalar(select(func.count()).select_from(DocumentACL))
    assert document is not None
    assert document.owner_id == user_id
    assert document.source_record_id == "record-1"
    assert document.ingestion_status == "partial"
    assert audit is not None
    assert audit.actor_id == user_id
    assert acl_count == 1
    with factory() as session:
        owner_read_access = session.scalar(
            select(DocumentACL).where(
                DocumentACL.document_id == body["document_id"],
                DocumentACL.user_id == user_id,
                DocumentACL.permission == "read",
            )
        )
    assert owner_read_access is not None


def test_ingestion_endpoint_rejects_client_filesystem_path(
    ingestion_api: tuple[TestClient, sessionmaker[Session], Path, FastAPI],
) -> None:
    client, factory, _, _ = ingestion_api
    user_id = create_user(factory, "staff-user", "staff")

    response = client.post(
        "/api/documents/ingest",
        headers=auth_headers(user_id),
        json=valid_payload(file_path="/private/document.pdf"),
    )

    assert response.status_code == 422
    assert "file_path" in response.text
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Document)) == 0


def test_ingestion_endpoint_returns_safe_error_for_invalid_fixture(
    ingestion_api: tuple[TestClient, sessionmaker[Session], Path, FastAPI],
) -> None:
    client, factory, _, _ = ingestion_api
    user_id = create_user(factory, "staff-user", "staff")

    response = client.post(
        "/api/documents/ingest",
        headers=auth_headers(user_id),
        json=valid_payload(file_ref="missing"),
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "The requested fixture could not be resolved."
    }
    assert "fixtures" not in response.text


class FailedResultAdapter:
    def ingest(
        self,
        source: str,
        path: Path,
        metadata: DocumentMetadata,
    ) -> IngestionResult:
        return IngestionResult(
            status="failed",
            pages=[],
            chunks=[],
            warnings=["Processing failed."],
        )


def test_failed_ingestion_returns_safe_error_and_persists_nothing(
    ingestion_api: tuple[TestClient, sessionmaker[Session], Path, FastAPI],
) -> None:
    client, factory, fixture_root, app = ingestion_api
    user_id = create_user(factory, "staff-user", "staff")
    app.dependency_overrides[get_document_ingestion_service] = lambda: (
        make_ingestion_service(
            factory,
            fixture_root,
            adapter=FailedResultAdapter(),
        )
    )

    response = client.post(
        "/api/documents/ingest",
        headers=auth_headers(user_id),
        json=valid_payload(),
    )

    assert response.status_code == 502
    assert response.json() == {"detail": "Document ingestion failed."}
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Document)) == 0


def test_duplicate_identity_is_updated_without_duplicate_document(
    ingestion_api: tuple[TestClient, sessionmaker[Session], Path, FastAPI],
) -> None:
    client, factory, _, _ = ingestion_api
    user_id = create_user(factory, "staff-user", "staff")
    headers = auth_headers(user_id)

    first = client.post(
        "/api/documents/ingest",
        headers=headers,
        json=valid_payload(),
    )
    second = client.post(
        "/api/documents/ingest",
        headers=headers,
        json=valid_payload(),
    )

    assert first.status_code == second.status_code == 200
    assert first.json()["document_id"] == second.json()["document_id"]
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(Document)) == 1


def test_database_error_is_not_exposed_to_client(
    ingestion_api: tuple[TestClient, sessionmaker[Session], Path, FastAPI],
) -> None:
    client, factory, fixture_root, app = ingestion_api
    user_id = create_user(factory, "staff-user", "staff")

    class BrokenPersistenceService(DocumentIngestionPersistenceService):
        def persist(self, *args, **kwargs) -> int:
            raise OperationalError(
                "database statement",
                {},
                RuntimeError("secret database detail"),
            )

    app.dependency_overrides[get_document_ingestion_service] = lambda: (
        make_ingestion_service(
            factory,
            fixture_root,
            persistence_service=BrokenPersistenceService(factory),
        )
    )

    response = client.post(
        "/api/documents/ingest",
        headers=auth_headers(user_id),
        json=valid_payload(),
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Document ingestion is temporarily unavailable."
    }
    assert "secret" not in response.text


def test_duplicate_identity_conflict_uses_safe_409_response(
    ingestion_api: tuple[TestClient, sessionmaker[Session], Path, FastAPI],
) -> None:
    client, factory, fixture_root, app = ingestion_api
    user_id = create_user(factory, "staff-user", "staff")

    class DuplicatePersistenceService(DocumentIngestionPersistenceService):
        def persist(self, *args, **kwargs) -> int:
            raise DuplicateDocumentIdentityError("private db details")

    app.dependency_overrides[get_document_ingestion_service] = lambda: (
        make_ingestion_service(
            factory,
            fixture_root,
            persistence_service=DuplicatePersistenceService(factory),
        )
    )

    response = client.post(
        "/api/documents/ingest",
        headers=auth_headers(user_id),
        json=valid_payload(),
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "The document identity conflicts with existing content."
    }
