from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    if settings.database_url is None:
        raise RuntimeError("DATABASE_URL is not configured.")

    try:
        url = make_url(settings.database_url.get_secret_value())
    except ArgumentError:
        raise ValueError("DATABASE_URL is invalid.") from None

    if settings.demo_mode and url.drivername not in {"sqlite", "sqlite+pysqlite"}:
        raise ValueError("Demo mode requires a local SQLite DATABASE_URL.")
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    elif url.drivername in {"sqlite", "sqlite+pysqlite"} and settings.demo_mode:
        return create_engine(
            url,
            connect_args={"check_same_thread": False},
            hide_parameters=True,
        )
    elif url.drivername != "postgresql+psycopg":
        raise ValueError(
            "DATABASE_URL must use PostgreSQL; SQLite is only available in demo mode."
        )

    if "sslmode" not in url.query:
        host = url.host or ""
        sslmode = "disable" if host in {"127.0.0.1", "localhost"} else "require"
        url = url.set(query={**url.query, "sslmode": sslmode})
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine())


def get_db() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
