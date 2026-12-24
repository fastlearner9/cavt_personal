import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app import database


def test_session_factory_uses_and_caches_existing_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine("sqlite://")
    monkeypatch.setattr(database, "get_engine", lambda: engine)
    database.get_session_factory.cache_clear()

    try:
        factory = database.get_session_factory()

        assert database.get_session_factory() is factory
        with factory() as session:
            assert session.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        database.get_session_factory.cache_clear()
        engine.dispose()


def test_get_db_reuses_and_closes_session_per_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine("sqlite://")
    sessions: list[TrackingSession] = []

    def create_session() -> TrackingSession:
        session = TrackingSession(bind=engine)
        sessions.append(session)
        return session

    monkeypatch.setattr(database, "get_session_factory", lambda: create_session)
    app = FastAPI()

    @app.get("/")
    def read_sessions(
        first: Session = Depends(database.get_db),
        second: Session = Depends(database.get_db),
    ) -> dict[str, bool]:
        return {"same_session": first is second}

    try:
        with TestClient(app) as client:
            response = client.get("/")

        assert response.status_code == 200
        assert response.json() == {"same_session": True}
        assert len(sessions) == 1
        assert sessions[0].close_called
    finally:
        engine.dispose()


def test_get_db_closes_session_when_request_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine("sqlite://")
    sessions: list[TrackingSession] = []

    def create_session() -> TrackingSession:
        session = TrackingSession(bind=engine)
        sessions.append(session)
        return session

    monkeypatch.setattr(database, "get_session_factory", lambda: create_session)
    app = FastAPI()

    @app.get("/")
    def failing_route(session: Session = Depends(database.get_db)) -> None:
        raise RuntimeError("request failed")

    try:
        with TestClient(app) as client:
            with pytest.raises(RuntimeError, match="request failed"):
                client.get("/")

        assert len(sessions) == 1
        assert sessions[0].close_called
    finally:
        engine.dispose()


class TrackingSession(Session):
    def __init__(self, bind: Engine) -> None:
        super().__init__(bind=bind)
        self.close_called = False

    def close(self) -> None:
        self.close_called = True
        super().close()
