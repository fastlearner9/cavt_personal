from pathlib import Path

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app import database
from app.config import settings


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


def test_demo_mode_accepts_local_sqlite_database(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(settings, "demo_mode", True)
    monkeypatch.setattr(
        settings,
        "database_url",
        SecretStr(f"sqlite:///{tmp_path / 'demo.db'}"),
    )
    database.get_engine.cache_clear()
    engine: Engine | None = None

    try:
        engine = database.get_engine()
        assert engine.dialect.name == "sqlite"
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        database.get_engine.cache_clear()
        if engine is not None:
            engine.dispose()


def test_demo_mode_rejects_remote_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "demo_mode", True)
    monkeypatch.setattr(
        settings,
        "database_url",
        SecretStr("postgresql://user:password@example.invalid/demo"),
    )
    database.get_engine.cache_clear()

    try:
        with pytest.raises(ValueError, match="local SQLite"):
            database.get_engine()
    finally:
        database.get_engine.cache_clear()


class TrackingSession(Session):
    def __init__(self, bind: Engine) -> None:
        super().__init__(bind=bind)
        self.close_called = False

    def close(self) -> None:
        self.close_called = True
        super().close()
