from collections.abc import Iterator

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import create_access_token, require_document_access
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
def document_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker[Session]]]:
    monkeypatch.setattr(
        settings,
        "jwt_secret_key",
        SecretStr("isolated-document-acl-test-signing-key"),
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

    class DocumentUpdate(BaseModel):
        title: str

    app = FastAPI()

    @app.get("/api/test-documents/{document_id}")
    def read_document(
        document: Document = Depends(require_document_access("read")),
    ) -> dict[str, int | str]:
        return {"id": document.id, "title": document.title}

    @app.patch("/api/test-documents/{document_id}")
    def update_document(
        update: DocumentUpdate,
        document: Document = Depends(require_document_access("write")),
        db: Session = Depends(get_db),
    ) -> dict[str, int | str]:
        document.title = update.title
        db.commit()
        return {"id": document.id, "title": document.title}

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


def grant_document_access(
    session_factory: sessionmaker[Session],
    document_id: int,
    user_id: int,
    permission: str,
) -> None:
    with session_factory.begin() as session:
        session.add(
            DocumentACL(
                document_id=document_id,
                user_id=user_id,
                permission=permission,
            )
        )


def grant_role_document_access(
    session_factory: sessionmaker[Session],
    document_id: int,
    role_name: str,
    permission: str,
) -> None:
    with session_factory.begin() as session:
        role = session.scalar(select(Role).where(Role.name == role_name))
        assert role is not None
        session.add(
            DocumentRoleACL(
                document_id=document_id,
                role_id=role.id,
                permission=permission,
            )
        )


def authorization_header(user_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def test_read_acl_allows_document_read(
    document_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_client
    user_id = create_user(session_factory, "reader")
    document_id = create_document(session_factory, user_id, "Restricted report")
    grant_document_access(session_factory, document_id, user_id, "read")

    response = client.get(
        f"/api/test-documents/{document_id}",
        headers=authorization_header(user_id),
    )

    assert response.status_code == 200
    assert response.json() == {"id": document_id, "title": "Restricted report"}


def test_write_acl_allows_document_update(
    document_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_client
    user_id = create_user(session_factory, "writer")
    document_id = create_document(session_factory, user_id, "Original title")
    grant_document_access(session_factory, document_id, user_id, "write")

    response = client.patch(
        f"/api/test-documents/{document_id}",
        headers=authorization_header(user_id),
        json={"title": "Updated title"},
    )

    assert response.status_code == 200
    assert response.json() == {"id": document_id, "title": "Updated title"}


def test_missing_acl_denies_access_without_revealing_existence(
    document_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_client
    user_id = create_user(session_factory, "staff-user", role="staff")
    document_id = create_document(session_factory, user_id, "Restricted report")
    headers = authorization_header(user_id)

    forbidden = client.get(
        f"/api/test-documents/{document_id}",
        headers=headers,
    )
    absent = client.get(
        "/api/test-documents/999999",
        headers=headers,
    )

    assert forbidden.status_code == 404
    assert forbidden.json() == absent.json() == {"detail": "Not Found"}


def test_document_grant_does_not_apply_to_another_document(
    document_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_client
    user_id = create_user(session_factory, "reader")
    first_document_id = create_document(session_factory, user_id, "Allowed report")
    second_document_id = create_document(session_factory, user_id, "Other report")
    grant_document_access(session_factory, first_document_id, user_id, "read")
    headers = authorization_header(user_id)

    allowed = client.get(
        f"/api/test-documents/{first_document_id}",
        headers=headers,
    )
    denied = client.get(
        f"/api/test-documents/{second_document_id}",
        headers=headers,
    )

    assert allowed.status_code == 200
    assert denied.status_code == 404
    assert denied.json() == {"detail": "Not Found"}


def test_read_only_acl_cannot_update_document(
    document_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_client
    user_id = create_user(session_factory, "reader")
    document_id = create_document(session_factory, user_id, "Original title")
    grant_document_access(session_factory, document_id, user_id, "read")

    response = client.patch(
        f"/api/test-documents/{document_id}",
        headers=authorization_header(user_id),
        json={"title": "Unauthorized title"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}

    read_response = client.get(
        f"/api/test-documents/{document_id}",
        headers=authorization_header(user_id),
    )
    assert read_response.json() == {"id": document_id, "title": "Original title"}


def test_unauthenticated_document_request_is_rejected(
    document_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = document_client

    response = client.get("/api/test-documents/1")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_role_read_grant_allows_document_read(
    document_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_client
    user_id = create_user(session_factory, "role-reader", role="records-reader")
    document_id = create_document(session_factory, user_id, "Role-readable report")
    grant_role_document_access(
        session_factory,
        document_id,
        "records-reader",
        "read",
    )

    response = client.get(
        f"/api/test-documents/{document_id}",
        headers=authorization_header(user_id),
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": document_id,
        "title": "Role-readable report",
    }


def test_role_write_grant_allows_document_update(
    document_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_client
    user_id = create_user(session_factory, "role-writer", role="records-writer")
    document_id = create_document(session_factory, user_id, "Original title")
    grant_role_document_access(
        session_factory,
        document_id,
        "records-writer",
        "write",
    )

    response = client.patch(
        f"/api/test-documents/{document_id}",
        headers=authorization_header(user_id),
        json={"title": "Updated by role"},
    )

    assert response.status_code == 200
    assert response.json() == {"id": document_id, "title": "Updated by role"}


def test_role_membership_without_document_grant_is_denied(
    document_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_client
    user_id = create_user(session_factory, "role-only", role="staff")
    document_id = create_document(session_factory, user_id, "Restricted report")

    response = client.get(
        f"/api/test-documents/{document_id}",
        headers=authorization_header(user_id),
    )

    assert response.status_code == 404


def test_role_grant_applies_only_to_its_document(
    document_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_client
    user_id = create_user(session_factory, "scoped-role-user", role="scoped-reader")
    granted_document_id = create_document(
        session_factory,
        user_id,
        "Granted document",
    )
    other_document_id = create_document(
        session_factory,
        user_id,
        "Other document",
    )
    grant_role_document_access(
        session_factory,
        granted_document_id,
        "scoped-reader",
        "read",
    )
    headers = authorization_header(user_id)

    granted = client.get(
        f"/api/test-documents/{granted_document_id}",
        headers=headers,
    )
    other = client.get(
        f"/api/test-documents/{other_document_id}",
        headers=headers,
    )

    assert granted.status_code == 200
    assert other.status_code == 404


def test_direct_or_role_grant_is_sufficient(
    document_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_client
    user_id = create_user(session_factory, "mixed-grants", role="mixed-reader")
    role_granted_document_id = create_document(
        session_factory,
        user_id,
        "Role grant",
    )
    direct_granted_document_id = create_document(
        session_factory,
        user_id,
        "Direct grant",
    )
    grant_role_document_access(
        session_factory,
        role_granted_document_id,
        "mixed-reader",
        "read",
    )
    grant_document_access(
        session_factory,
        direct_granted_document_id,
        user_id,
        "read",
    )

    role_granted = client.get(
        f"/api/test-documents/{role_granted_document_id}",
        headers=authorization_header(user_id),
    )
    direct_granted = client.get(
        f"/api/test-documents/{direct_granted_document_id}",
        headers=authorization_header(user_id),
    )

    assert role_granted.status_code == 200
    assert direct_granted.status_code == 200


def test_role_read_and_write_permissions_are_independent(
    document_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_client
    user_id = create_user(session_factory, "permission-specific", role="limited-role")
    read_document_id = create_document(session_factory, user_id, "Read only")
    write_document_id = create_document(session_factory, user_id, "Write only")
    grant_role_document_access(
        session_factory,
        read_document_id,
        "limited-role",
        "read",
    )
    grant_role_document_access(
        session_factory,
        write_document_id,
        "limited-role",
        "write",
    )
    headers = authorization_header(user_id)

    read_response = client.get(
        f"/api/test-documents/{read_document_id}",
        headers=headers,
    )
    read_only_update = client.patch(
        f"/api/test-documents/{read_document_id}",
        headers=headers,
        json={"title": "Must remain unchanged"},
    )
    write_only_read = client.get(
        f"/api/test-documents/{write_document_id}",
        headers=headers,
    )
    write_response = client.patch(
        f"/api/test-documents/{write_document_id}",
        headers=headers,
        json={"title": "Writable"},
    )

    assert read_response.status_code == 200
    assert read_only_update.status_code == 404
    assert write_only_read.status_code == 404
    assert write_response.status_code == 200


def test_jwt_role_claim_does_not_grant_document_access(
    document_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = document_client
    user_id = create_user(session_factory, "jwt-role-claim")
    document_id = create_document(session_factory, user_id, "Restricted report")
    token = jwt.encode(
        {"sub": str(user_id), "roles": ["staff"]},
        "isolated-document-acl-test-signing-key",
        algorithm="HS256",
    )

    response = client.get(
        f"/api/test-documents/{document_id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404
