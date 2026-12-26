import re
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL, make_url
from sqlalchemy.exc import ArgumentError, DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    active_database_url = settings.active_database_url
    if active_database_url is None:
        raise RuntimeError("DATABASE_URL is not configured.")

    try:
        url = make_url(active_database_url.get_secret_value())
    except ArgumentError:
        raise ValueError("DATABASE_URL is invalid.") from None

    if settings.cavt_dataset == "imported":
        if settings.demo_mode:
            raise ValueError("The imported dataset requires PostgreSQL.")
        _ensure_imported_database_exists(url)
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


def _ensure_imported_database_exists(target_url: URL) -> None:
    if settings.database_url is None:
        raise RuntimeError("DATABASE_URL is required for the imported dataset.")

    base_url = make_url(settings.database_url.get_secret_value())
    if base_url.drivername in {"postgres", "postgresql"}:
        base_url = base_url.set(drivername="postgresql+psycopg")
    if target_url.drivername in {"postgres", "postgresql"}:
        target_url = target_url.set(drivername="postgresql+psycopg")
    if (
        base_url.drivername != "postgresql+psycopg"
        or target_url.drivername != "postgresql+psycopg"
    ):
        raise ValueError("The imported dataset requires PostgreSQL.")
    if (
        (base_url.host or "").casefold()
        not in {"localhost", "127.0.0.1", "::1", "postgres"}
        or (target_url.host or "").casefold()
        not in {"localhost", "127.0.0.1", "::1", "postgres"}
    ):
        raise ValueError("Imported files may only be stored in local PostgreSQL.")
    if (
        base_url.host != target_url.host
        or base_url.port != target_url.port
        or base_url.database == target_url.database
    ):
        raise ValueError(
            "The imported database must be separate from the configured database."
        )
    database_name = target_url.database or ""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", database_name):
        raise ValueError("The imported database name is invalid.")

    admin_url = base_url.set(database="postgres")
    if "sslmode" not in admin_url.query:
        admin_url = admin_url.set(query={**admin_url.query, "sslmode": "disable"})
    admin_engine = create_engine(
        admin_url,
        isolation_level="AUTOCOMMIT",
        hide_parameters=True,
    )
    try:
        with admin_engine.connect() as connection:
            exists = connection.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :database_name"),
                {"database_name": database_name},
            ).scalar_one_or_none()
            if exists is None:
                try:
                    connection.exec_driver_sql(f'CREATE DATABASE "{database_name}"')
                except DBAPIError as exc:
                    if getattr(exc.orig, "sqlstate", None) != "42P04":
                        raise
    finally:
        admin_engine.dispose()


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine())


def get_db() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
