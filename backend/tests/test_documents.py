from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes.documents import router as documents_router
from app.auth import create_access_token
from app.config import settings
from app.database import get_db
from app.models import (
    Document,
    DocumentACL,
    DocumentRoleACL,
    Role,
    User,
    user_roles,
)


@pytest.fixture
def document_api_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker[Session]]]:
    monkeypatch.setattr(
        settings,
        "jwt_secret_key",
        SecretStr("isolated-document-api-test-signing-key"),
    )
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Role.__table__.create(engine)
    User.__table__.create(engine)
    user_roles.create(engine)
    Document.__table__.create(engine)
    DocumentACL.__table__.create(engine)
    DocumentRoleACL.__table__.create(engine)
    test_session_factory = sessionmaker(bind=engine)

    def override_get_db() -> Iterator[Session]:
        with test_session_factory() as session:
            yield session

    app = FastAPI()
    app.include_router(documents_router, prefix="/api")
    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, test_session_factory
    finally:
        engine.dispose()


def create_user(
    session_factory: sessionmaker[Session],
    username: str,
    *,
    role: str | None = None,
    roles: tuple[str, ...] = (),
) -> int:
    with session_factory.begin() as session:
        user = User(username=username, password_hash="unused-test-hash")
        role_names = ((role,) if role is not None else ()) + roles
        user.roles.extend(Role(name=role_name) for role_name in role_names)
        session.add(user)
        session.flush()
        return user.id


def create_document(
    session_factory: sessionmaker[Session],
    owner_id: int,
    title: str,
) -> int:
    with session_factory.begin() as session:
        document = Document(
            title=title,
            document_type="test",
            owner_id=owner_id,
            version="1",
        )
        session.add(document)
        session.flush()
        return document.id


def grant_permission(
    session_factory: sessionmaker[Session],
    user_id: int,
    document_id: int,
    permission: str = "read",
) -> None:
    with session_factory.begin() as session:
        session.add(
            DocumentACL(
                user_id=user_id,
                document_id=document_id,
                permission=permission,
            )
        )


def grant_role_permission(
    session_factory: sessionmaker[Session],
    role_name: str,
    document_id: int,
    permission: str,
) -> None:
    with session_factory.begin() as session:
        role = session.scalar(select(Role).where(Role.name == role_name))
        assert role is not None
        session.add(
            DocumentRoleACL(
                role_id=role.id,
                document_id=document_id,
                permission=permission,
            )
        )


def auth_headers(user_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def test_list_returns_only_documents_with_explicit_read_acl(
    document_api_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_api_client
    user_id = create_user(session_factory, "staff-user", role="staff")
    readable_id = create_document(session_factory, user_id, "Readable")
    write_only_id = create_document(session_factory, user_id, "Write only")
    ungranted_id = create_document(session_factory, user_id, "No grant")
    grant_permission(session_factory, user_id, readable_id, "read")
    grant_permission(session_factory, user_id, write_only_id, "write")

    response = client.get("/api/documents", headers=auth_headers(user_id))

    assert response.status_code == 200
    assert response.json() == [{"id": readable_id, "title": "Readable"}]
    assert write_only_id not in {item["id"] for item in response.json()}
    assert ungranted_id not in {item["id"] for item in response.json()}
    assert set(response.json()[0]) == {"id", "title"}


def test_get_returns_authorized_document(
    document_api_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_api_client
    user_id = create_user(session_factory, "reader")
    document_id = create_document(session_factory, user_id, "Visible title")
    grant_permission(session_factory, user_id, document_id, "read")

    response = client.get(
        f"/api/documents/{document_id}",
        headers=auth_headers(user_id),
    )

    assert response.status_code == 200
    assert response.json() == {"id": document_id, "title": "Visible title"}


def test_get_denies_document_without_read_grant(
    document_api_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_api_client
    user_id = create_user(session_factory, "staff-user", role="staff")
    document_id = create_document(session_factory, user_id, "Restricted")

    response = client.get(
        f"/api/documents/{document_id}",
        headers=auth_headers(user_id),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_inaccessible_and_nonexistent_documents_share_404_response(
    document_api_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_api_client
    user_id = create_user(session_factory, "reader")
    inaccessible_id = create_document(session_factory, user_id, "Restricted")
    headers = auth_headers(user_id)

    inaccessible = client.get(
        f"/api/documents/{inaccessible_id}",
        headers=headers,
    )
    nonexistent = client.get(
        "/api/documents/999999",
        headers=headers,
    )

    assert inaccessible.status_code == nonexistent.status_code == 404
    assert inaccessible.json() == nonexistent.json() == {"detail": "Not Found"}


def test_unauthenticated_requests_are_rejected(
    document_api_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = document_api_client

    list_response = client.get("/api/documents")
    detail_response = client.get("/api/documents/1")

    assert list_response.status_code == detail_response.status_code == 401
    assert list_response.headers["www-authenticate"] == "Bearer"
    assert detail_response.headers["www-authenticate"] == "Bearer"


def test_user_cannot_list_or_retrieve_another_users_document(
    document_api_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_api_client
    first_user_id = create_user(session_factory, "first-user")
    second_user_id = create_user(session_factory, "second-user")
    first_document_id = create_document(
        session_factory,
        first_user_id,
        "First user's document",
    )
    second_document_id = create_document(
        session_factory,
        second_user_id,
        "Second user's document",
    )
    grant_permission(session_factory, first_user_id, first_document_id, "read")
    grant_permission(session_factory, second_user_id, second_document_id, "read")

    headers = auth_headers(first_user_id)
    list_response = client.get("/api/documents", headers=headers)
    detail_response = client.get(
        f"/api/documents/{second_document_id}",
        headers=headers,
    )

    assert list_response.status_code == 200
    assert list_response.json() == [
        {"id": first_document_id, "title": "First user's document"}
    ]
    assert second_document_id not in {item["id"] for item in list_response.json()}
    assert detail_response.status_code == 404
    assert detail_response.json() == {"detail": "Not Found"}


def test_list_includes_role_read_grants_without_duplicates(
    document_api_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_api_client
    user_id = create_user(
        session_factory,
        "multi-role-reader",
        roles=("first-reader", "second-reader"),
    )
    both_role_grants_id = create_document(
        session_factory,
        user_id,
        "Granted through both roles",
    )
    one_role_grant_id = create_document(
        session_factory,
        user_id,
        "Granted through one role",
    )
    write_only_id = create_document(
        session_factory,
        user_id,
        "Role write only",
    )
    grant_role_permission(
        session_factory,
        "first-reader",
        both_role_grants_id,
        "read",
    )
    grant_role_permission(
        session_factory,
        "second-reader",
        both_role_grants_id,
        "read",
    )
    grant_role_permission(
        session_factory,
        "first-reader",
        one_role_grant_id,
        "read",
    )
    grant_role_permission(
        session_factory,
        "second-reader",
        write_only_id,
        "write",
    )

    response = client.get("/api/documents", headers=auth_headers(user_id))

    assert response.status_code == 200
    returned_ids = [item["id"] for item in response.json()]
    assert returned_ids == [both_role_grants_id, one_role_grant_id]
    assert len(returned_ids) == len(set(returned_ids))
