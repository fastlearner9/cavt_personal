from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes.search import (
    get_document_search_service,
    router as search_router,
)
from app.auth import create_access_token
from app.config import settings
from app.database import get_db
from app.models import User
from app.services.document_search import DocumentSearchResult


class StubDocumentSearchService:
    def __init__(
        self,
        *,
        authorized_user_id: int | None,
        results: list[DocumentSearchResult],
    ) -> None:
        self.authorized_user_id = authorized_user_id
        self.results = results
        self.calls: list[dict[str, int | str]] = []

    def search(
        self,
        query: str,
        *,
        user_id: int,
        limit: int,
        offset: int,
    ) -> list[DocumentSearchResult]:
        self.calls.append(
            {
                "query": query,
                "user_id": user_id,
                "limit": limit,
                "offset": offset,
            }
        )
        if user_id != self.authorized_user_id:
            return []
        return self.results


@pytest.fixture
def search_api(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, sessionmaker[Session], FastAPI]]:
    monkeypatch.setattr(
        settings,
        "jwt_secret_key",
        SecretStr("isolated-search-api-test-signing-key"),
    )
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    User.__table__.create(engine)
    factory = sessionmaker(bind=engine)

    def override_get_db() -> Iterator[Session]:
        with factory() as session:
            yield session

    app = FastAPI()
    app.include_router(search_router, prefix="/api")
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, factory, app
    finally:
        engine.dispose()


def _create_user(factory: sessionmaker[Session], username: str) -> int:
    with factory.begin() as session:
        user = User(username=username, password_hash="unused-test-hash")
        session.add(user)
        session.flush()
        return user.id


def _auth_headers(user_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def _search_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "query": "invoice details",
        "page_number": 1,
        "page_size": 20,
    }
    payload.update(overrides)
    return payload


def _result(
    *,
    chunk_id: int = 17,
    document_id: int = 9,
    page_number: int = 3,
    text: str = "Authorized citation text",
    score: float = 1 / 61,
) -> DocumentSearchResult:
    return DocumentSearchResult(
        chunk_id=chunk_id,
        document_id=document_id,
        page_number=page_number,
        text=text,
        relevance_score=score,
    )


def _override_search_service(
    app: FastAPI,
    service: StubDocumentSearchService,
) -> None:
    app.dependency_overrides[get_document_search_service] = lambda: service


def test_search_endpoint_requires_authentication(
    search_api: tuple[TestClient, sessionmaker[Session], FastAPI],
) -> None:
    client, _, _ = search_api

    response = client.post("/api/search", json=_search_payload())

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_search_endpoint_returns_ranked_results_and_maps_pagination(
    search_api: tuple[TestClient, sessionmaker[Session], FastAPI],
) -> None:
    client, factory, app = search_api
    user_id = _create_user(factory, "search-api-reader")
    service = StubDocumentSearchService(
        authorized_user_id=user_id,
        results=[_result()],
    )
    _override_search_service(app, service)

    response = client.post(
        "/api/search",
        headers=_auth_headers(user_id),
        json=_search_payload(page_number=3, page_size=5),
    )

    assert response.status_code == 200
    assert response.json() == {
        "results": [
            {
                "chunk_id": 17,
                "document_id": 9,
                "page_number": 3,
                "citation_text": "Authorized citation text",
                "relevance_score": 1 / 61,
            }
        ],
        "page_number": 3,
        "page_size": 5,
    }
    assert service.calls == [
        {
            "query": "invoice details",
            "user_id": user_id,
            "limit": 5,
            "offset": 10,
        }
    ]


def test_search_endpoint_returns_empty_result_list(
    search_api: tuple[TestClient, sessionmaker[Session], FastAPI],
) -> None:
    client, factory, app = search_api
    user_id = _create_user(factory, "empty-search-reader")
    service = StubDocumentSearchService(authorized_user_id=user_id, results=[])
    _override_search_service(app, service)

    response = client.post(
        "/api/search",
        headers=_auth_headers(user_id),
        json=_search_payload(),
    )

    assert response.status_code == 200
    assert response.json()["results"] == []


def test_search_endpoint_does_not_return_inaccessible_documents(
    search_api: tuple[TestClient, sessionmaker[Session], FastAPI],
) -> None:
    client, factory, app = search_api
    authorized_user_id = _create_user(factory, "authorized-user")
    other_user_id = _create_user(factory, "other-user")
    service = StubDocumentSearchService(
        authorized_user_id=authorized_user_id,
        results=[_result(text="Restricted document content")],
    )
    _override_search_service(app, service)

    response = client.post(
        "/api/search",
        headers=_auth_headers(other_user_id),
        json=_search_payload(),
    )

    assert response.status_code == 200
    assert response.json()["results"] == []
    assert "Restricted document content" not in response.text
    assert service.calls[0]["user_id"] == other_user_id


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"query": "   "}, "query"),
        ({"page_number": 0}, "page_number"),
        ({"page_size": 0}, "page_size"),
        ({"page_size": 101}, "page_size"),
        ({"user_id": 123}, "user_id"),
    ],
)
def test_search_endpoint_rejects_invalid_request_fields(
    search_api: tuple[TestClient, sessionmaker[Session], FastAPI],
    overrides: dict[str, object],
    field: str,
) -> None:
    client, factory, app = search_api
    user_id = _create_user(factory, f"invalid-{field}")
    service = StubDocumentSearchService(authorized_user_id=user_id, results=[])
    _override_search_service(app, service)

    response = client.post(
        "/api/search",
        headers=_auth_headers(user_id),
        json=_search_payload(**overrides),
    )

    assert response.status_code == 422
    assert field in response.text
    assert service.calls == []
