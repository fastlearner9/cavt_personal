import json
import os
import socket
import threading
import time
from urllib.error import URLError
from urllib.request import urlopen

import uvicorn
from alembic import command
from alembic.config import Config
from packaging.version import Version
from sqlalchemy import text

from app.config import BACKEND_DIR, settings
from app.database import get_engine
from app.eval_audit import audit
from app.live_evaluate import run_live
from app.postgres_seed import seed


HOST = "127.0.0.1"


def _validate_database() -> None:
    if settings.demo_mode:
        raise RuntimeError("Evaluation requires DEMO_MODE=false.")
    if settings.embedding_mode != "e5":
        raise RuntimeError("Evaluation requires EMBEDDING_MODE=e5.")
    if settings.gemini_enabled or settings.answer_mode != "extractive":
        raise RuntimeError("Evaluation requires Gemini disabled and extractive answers.")
    if settings.database_url is None:
        raise RuntimeError("Evaluation requires DATABASE_URL.")

    engine = get_engine()
    with engine.connect() as connection:
        database_name = connection.execute(text("select current_database()")).scalar_one()
        server_version = connection.execute(
            text("select current_setting('server_version_num')::integer")
        ).scalar_one()

    if not database_name.endswith("_test"):
        raise RuntimeError("Refusing to seed evaluation data outside a *_test database.")
    if server_version < 180000:
        raise RuntimeError("Live evaluation requires PostgreSQL 18 or newer.")


def _validate_pgvector() -> None:
    with get_engine().connect() as connection:
        vector_version = connection.execute(
            text("select extversion from pg_extension where extname = 'vector'")
        ).scalar_one_or_none()
    if vector_version is None or Version(vector_version) < Version("0.8.7"):
        raise RuntimeError("Live evaluation requires pgvector 0.8.7 or newer.")


def _create_listener() -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind((HOST, 0))
    listener.listen(2048)
    listener.setblocking(False)
    return listener


def _wait_until_ready(
    server: uvicorn.Server,
    thread: threading.Thread,
    port: int,
) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if not thread.is_alive() or server.started:
            break
        time.sleep(0.05)

    if not thread.is_alive() or not server.started:
        raise RuntimeError("Evaluation API failed to start.")

    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            with urlopen(f"http://{HOST}:{port}/api/health", timeout=1) as response:
                if response.status == 200:
                    return
        except (URLError, TimeoutError):
            time.sleep(0.1)
    raise RuntimeError("Evaluation API health check failed.")


def run() -> dict:
    if not audit()["passed"]:
        raise RuntimeError("Evaluation manifest audit failed.")
    if os.environ.get("HF_HUB_OFFLINE") != "1":
        raise RuntimeError("Evaluation requires HF_HUB_OFFLINE=1.")

    _validate_database()
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    _validate_pgvector()
    seed_result = seed()

    listener = _create_listener()
    port = listener.getsockname()[1]
    config = uvicorn.Config(
        "app.main:app",
        host=HOST,
        port=port,
        log_level="warning",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(
        target=server.run,
        kwargs={"sockets": [listener]},
        name="cavt-eval-api",
        daemon=True,
    )
    try:
        thread.start()
        _wait_until_ready(server, thread, port)
        metrics = run_live(f"http://{HOST}:{port}")
    finally:
        server.should_exit = True
        if thread.ident is not None:
            thread.join(timeout=10)
        listener.close()
        if thread.is_alive():
            raise RuntimeError("Evaluation API did not shut down cleanly.")

    return {"seed": seed_result, "evaluation": metrics}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
