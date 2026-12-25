from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes.auth import router as auth_router
from app.auth import (
    JWT_ALGORITHM,
    get_current_user,
    require_roles,
)
from app.config import settings
from app.database import get_db
from app.models import Role, User, user_roles
from app.security import hash_password


TEST_SECRET = "test-only-signing-key-not-for-production"


@pytest.fixture
def auth_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker[Session]]]:
    monkeypatch.setattr(settings, "jwt_secret_key", SecretStr(TEST_SECRET))
    monkeypatch.setattr(settings, "access_token_expire_minutes", 30)
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Role.__table__.create(engine)
    User.__table__.create(engine)
    user_roles.create(engine)
    test_session_factory = sessionmaker(bind=engine)

    def override_get_db() -> Iterator[Session]:
        with test_session_factory() as session:
            yield session

    app = FastAPI()
    app.include_router(auth_router, prefix="/api")

    @app.get("/api/test-current-user")
    def read_current_user(
        user: User = Depends(get_current_user),
    ) -> dict[str, int]:
        return {"user_id": user.id}

    @app.get("/api/test-staff")
    def read_staff_resource(
        user: User = Depends(require_roles("staff")),
    ) -> dict[str, str]:
        return {"role": "staff", "username": user.username}

    @app.get("/api/test-reviewer")
    def read_reviewer_resource(
        user: User = Depends(require_roles("reviewer")),
    ) -> dict[str, str]:
        return {"role": "reviewer", "username": user.username}

    @app.get("/api/test-staff-or-reviewer")
    def read_shared_resource(
        user: User = Depends(require_roles("staff", "reviewer")),
    ) -> dict[str, str]:
        return {"username": user.username}

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, test_session_factory
    finally:
        engine.dispose()


def add_user(
    session_factory: sessionmaker[Session],
    username: str,
    password: str,
    *,
    is_active: bool = True,
    roles: tuple[str, ...] = (),
) -> int:
    with session_factory.begin() as session:
        user = User(
            username=username,
            password_hash=hash_password(password),
            is_active=is_active,
        )
        user.roles.extend(Role(name=role_name) for role_name in roles)
        session.add(user)
        session.flush()
        return user.id


def test_login_returns_signed_token_and_current_user(
    auth_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = auth_client
    user_id = add_user(session_factory, "alice", "correct password")

    response = client.post(
        "/api/auth/login",
        json={"username": "alice", "password": "correct password"},
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access_token", "token_type", "username", "roles"}
    assert body["token_type"] == "bearer"
    assert body["username"] == "alice"
    assert body["roles"] == []

    profile_response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert profile_response.status_code == 200
    assert profile_response.json() == {"username": "alice", "roles": []}

    claims = jwt.decode(
        body["access_token"],
        TEST_SECRET,
        algorithms=[JWT_ALGORITHM],
    )
    assert claims["sub"] == str(user_id)
    assert isinstance(claims["iat"], int)
    assert isinstance(claims["exp"], int)
    assert 0 < claims["exp"] - claims["iat"] <= 30 * 60

    current_user_response = client.get(
        "/api/test-current-user",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert current_user_response.status_code == 200
    assert current_user_response.json() == {"user_id": user_id}


@pytest.mark.parametrize(
    ("username", "password", "create_account"),
    [
        ("alice", "incorrect password", True),
        ("unknown", "incorrect password", False),
    ],
)
def test_login_rejects_invalid_credentials_generically(
    auth_client: tuple[TestClient, sessionmaker[Session]],
    username: str,
    password: str,
    create_account: bool,
) -> None:
    client, session_factory = auth_client
    if create_account:
        add_user(session_factory, "alice", "correct password")

    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid username or password"}
    assert "access_token" not in response.json()


def test_login_rejects_inactive_user(
    auth_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = auth_client
    add_user(
        session_factory,
        "inactive",
        "correct password",
        is_active=False,
    )

    response = client.post(
        "/api/auth/login",
        json={"username": "inactive", "password": "correct password"},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid username or password"}


def test_current_user_rejects_invalid_token(
    auth_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = auth_client

    response = client.get(
        "/api/test-current-user",
        headers={"Authorization": "Bearer not.a.valid.token"},
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_current_user_rejects_expired_token(
    auth_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = auth_client
    user_id = add_user(session_factory, "alice", "correct password")
    now = datetime.now(timezone.utc)
    expired_token = jwt.encode(
        {
            "sub": str(user_id),
            "iat": now - timedelta(minutes=2),
            "exp": now - timedelta(minutes=1),
        },
        TEST_SECRET,
        algorithm=JWT_ALGORITHM,
    )

    response = client.get(
        "/api/test-current-user",
        headers={"Authorization": f"Bearer {expired_token}"},
    )

    assert response.status_code == 401


def test_current_user_rejects_missing_token(
    auth_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = auth_client

    response = client.get("/api/test-current-user")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_staff_can_access_staff_protected_endpoint(
    auth_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = auth_client
    add_user(
        session_factory,
        "staff-user",
        "correct password",
        roles=("staff",),
    )
    token = login_token(client, "staff-user")

    response = client.get(
        "/api/test-staff",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {"role": "staff", "username": "staff-user"}


def test_reviewer_can_access_reviewer_protected_endpoint(
    auth_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = auth_client
    add_user(
        session_factory,
        "reviewer-user",
        "correct password",
        roles=("reviewer",),
    )
    token = login_token(client, "reviewer-user")

    response = client.get(
        "/api/test-reviewer",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {"role": "reviewer", "username": "reviewer-user"}


def test_staff_is_rejected_from_reviewer_endpoint(
    auth_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = auth_client
    add_user(
        session_factory,
        "staff-user",
        "correct password",
        roles=("staff",),
    )
    token = login_token(client, "staff-user")

    response = client.get(
        "/api/test-reviewer",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "Insufficient permissions"}


def test_user_without_roles_is_rejected(
    auth_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = auth_client
    user_id = add_user(session_factory, "unassigned", "correct password")
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": str(user_id),
            "roles": ["staff", "reviewer"],
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        TEST_SECRET,
        algorithm=JWT_ALGORITHM,
    )

    response = client.get(
        "/api/test-staff",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


def test_role_protected_endpoint_rejects_unauthenticated_request(
    auth_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = auth_client

    response = client.get("/api/test-reviewer")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_multiple_required_roles_allow_either_role(
    auth_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = auth_client
    add_user(
        session_factory,
        "staff-user",
        "correct password",
        roles=("staff",),
    )
    token = login_token(client, "staff-user")

    response = client.get(
        "/api/test-staff-or-reviewer",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200


def login_token(client: TestClient, username: str) -> str:
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": "correct password"},
    )

    assert response.status_code == 200
    return response.json()["access_token"]
