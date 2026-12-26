import argparse
import asyncio
import json
import os
import socket
import threading
import time
import uuid
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import uvicorn
from alembic import command
from alembic.config import Config
from packaging.version import Version
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import BACKEND_DIR, settings
from app.database import get_engine, get_session_factory
from app.eval_audit import audit
from app.eval_manifest import (
    audit_judging_questions,
    audit_phase3_questions,
    load_questions,
)
from app.holdout_evaluate import (
    audit_holdout_references,
    load_holdout_questions,
    run_holdout_evaluation,
)
from app.live_evaluate import run_live
from app.postgres_seed import seed
from app.synthetic_corpus import generate


HOST = "127.0.0.1"


def _validate_database(*, allow_tune_split: bool = False) -> None:
    if settings.demo_mode:
        raise RuntimeError("Evaluation requires DEMO_MODE=false.")
    if settings.embedding_mode != "e5":
        raise RuntimeError("Evaluation requires EMBEDDING_MODE=e5.")
    if allow_tune_split and (
        settings.gemini_enabled or settings.answer_mode.casefold() == "gemini"
    ):
        if not settings.gemini_enabled or settings.answer_mode.casefold() != "gemini":
            raise RuntimeError(
                "Gemini tuning evaluation requires Gemini enabled and ANSWER_MODE=gemini."
            )
        if (
            settings.gemini_api_key is None
            or not settings.gemini_api_key.get_secret_value().strip()
        ):
            raise RuntimeError(
                "Generated tuning evaluation requires GEMINI_API_KEY."
            )
    elif settings.gemini_enabled or settings.answer_mode != "extractive":
        raise RuntimeError("Evaluation requires Gemini disabled and extractive answers.")
    if settings.database_url is None:
        raise RuntimeError("Evaluation requires DATABASE_URL.")

    database_url = settings.database_url.get_secret_value()
    url = make_url(database_url)
    if url.host not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("Evaluation requires a loopback PostgreSQL database.")
    if not url.database or not url.database.endswith("_test"):
        raise RuntimeError("Refusing to evaluate outside a *_test database.")

    engine = get_engine()
    with engine.connect() as connection:
        database_name = connection.execute(text("select current_database()")).scalar_one()
        server_version = connection.execute(
            text("select current_setting('server_version_num')::integer")
        ).scalar_one()

    if not database_name.endswith("_test"):
        raise RuntimeError("Refusing to evaluate outside a *_test database.")
    if server_version < 180000:
        raise RuntimeError("Live evaluation requires PostgreSQL 18 or newer.")


def _create_isolated_database() -> tuple[SecretStr, str, str]:
    if settings.database_url is None:
        raise RuntimeError("Evaluation requires DATABASE_URL.")
    original_url = settings.database_url
    database_url = original_url.get_secret_value()
    base_url = make_url(database_url)
    database_name = f"cavt_eval_{uuid.uuid4().hex[:12]}_test"
    admin_engine = create_engine(
        base_url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
    )
    try:
        with admin_engine.connect() as connection:
            server_version = connection.execute(
                text("select current_setting('server_version_num')::integer")
            ).scalar_one()
            if server_version < 180000:
                raise RuntimeError(
                    "Live evaluation requires PostgreSQL 18 or newer."
                )
            connection.execute(text(f"CREATE DATABASE {database_name}"))
    finally:
        admin_engine.dispose()

    get_engine().dispose()
    settings.database_url = SecretStr(
        base_url.set(database=database_name).render_as_string(
            hide_password=False
        )
    )
    get_engine.cache_clear()
    get_session_factory.cache_clear()
    return original_url, database_url, database_name


def _drop_isolated_database(database_url: str, database_name: str) -> None:
    admin_engine = create_engine(
        make_url(database_url).set(database="postgres"),
        isolation_level="AUTOCOMMIT",
    )
    try:
        with admin_engine.connect() as connection:
            connection.execute(text(f"DROP DATABASE IF EXISTS {database_name}"))
    finally:
        admin_engine.dispose()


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


def run(
    questions_path: Path | None = None,
    *,
    holdout_path: Path | None = None,
    browser_smoke: bool = False,
    load_test: bool = False,
    bootstrap_test: bool = False,
    judging_split: str | None = None,
) -> dict:
    modes = (browser_smoke, load_test, bootstrap_test)
    if questions_path is not None and holdout_path is not None:
        raise ValueError("Phase 3 and holdout question files cannot be combined.")
    if sum(modes) > 1:
        raise ValueError("Smoke-test modes cannot be combined.")
    if any(modes) and (questions_path is not None or holdout_path is not None):
        raise ValueError(
            "Smoke-test modes and a question manifest cannot be combined."
        )
    if judging_split not in {None, "tune", "check"}:
        raise ValueError("Judging split must be either 'tune' or 'check'.")
    if judging_split is not None and questions_path is None:
        raise ValueError("A judging split requires a question manifest.")
    questions = None
    holdout_questions = None
    question_audit = None
    holdout_reference_audit = None
    if any(modes):
        pass
    elif holdout_path is not None:
        holdout_questions = load_holdout_questions(holdout_path)
    elif questions_path is None:
        question_audit = audit()
    else:
        questions = load_questions(questions_path)
        if judging_split is None:
            question_audit = audit_phase3_questions(questions)
        else:
            question_audit = audit_judging_questions(questions)
        if not question_audit["passed"]:
            raise RuntimeError(
                f"Question manifest audit failed: "
                f"{question_audit['errors']}"
            )
        if judging_split is not None:
            check_set = judging_split == "check"
            questions = [
                question
                for question in questions
                if question["held_out"] is check_set
            ]
    if os.environ.get("HF_HUB_OFFLINE") != "1":
        raise RuntimeError("Evaluation requires HF_HUB_OFFLINE=1.")

    tune_split_allowed = (
        questions_path is not None
        and questions_path.resolve()
        == (BACKEND_DIR / "eval" / "questions_judging_v1.jsonl").resolve()
        and judging_split == "tune"
    )
    _validate_database(allow_tune_split=tune_split_allowed)
    original_settings_url, database_url, database_name = (
        _create_isolated_database()
    )
    listener = None
    thread = None
    server = None
    try:
        command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
        _validate_pgvector()
        if bootstrap_test:
            from app.bootstrap import run as run_bootstrap

            old_bootstrap_setting = os.environ.get("BOOTSTRAP_SYNTHETIC_DATA")
            try:
                os.environ["BOOTSTRAP_SYNTHETIC_DATA"] = "false"
                disabled_boot = run_bootstrap()
                os.environ["BOOTSTRAP_SYNTHETIC_DATA"] = "true"
                first_boot = run_bootstrap()
                second_boot = run_bootstrap()
            finally:
                if old_bootstrap_setting is None:
                    os.environ.pop("BOOTSTRAP_SYNTHETIC_DATA", None)
                else:
                    os.environ["BOOTSTRAP_SYNTHETIC_DATA"] = old_bootstrap_setting
            if disabled_boot.get("synthetic_seeded"):
                raise RuntimeError("Bootstrap seeded despite being disabled.")
            if not first_boot.get("synthetic_seeded"):
                raise RuntimeError(f"First bootstrap did not seed: {first_boot}")
            if second_boot.get("synthetic_seeded") or second_boot.get("reason") != (
                "synthetic corpus exists"
            ):
                raise RuntimeError(f"Repeated bootstrap was not idempotent: {second_boot}")
            seed_result = first_boot["seed"]
            if (
                seed_result["documents"] != len(generate())
                or seed_result["restricted_documents"] != 15
            ):
                raise RuntimeError(f"Bootstrap corpus counts are incorrect: {seed_result}")
            metrics = {
                "disabled_boot": disabled_boot,
                "first_boot": first_boot,
                "repeat_boot": second_boot,
            }
        else:
            seed_result = seed()
            if holdout_questions is not None:
                holdout_reference_audit = audit_holdout_references(
                    holdout_questions
                )
                if not holdout_reference_audit["passed"]:
                    raise RuntimeError(
                        "Holdout record/user reference audit failed: "
                        f"{holdout_reference_audit}"
                    )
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
            thread.start()
            _wait_until_ready(server, thread, port)
            if browser_smoke:
                from app.browser_smoke import run as run_browser_smoke

                metrics = asyncio.run(
                    run_browser_smoke(f"http://{HOST}:{port}")
                )
            elif load_test:
                from app.live_load_test import run as run_load_test

                metrics = run_load_test(f"http://{HOST}:{port}", requests=100)
            elif holdout_questions is not None:
                metrics = run_holdout_evaluation(
                    f"http://{HOST}:{port}",
                    holdout_questions,
                )
            else:
                metrics = run_live(
                    f"http://{HOST}:{port}",
                    questions=questions,
                )
    finally:
        if server is not None:
            server.should_exit = True
        if thread is not None and thread.ident is not None:
            thread.join(timeout=10)
        if listener is not None:
            listener.close()
        try:
            if thread is not None and thread.is_alive():
                raise RuntimeError("Evaluation API did not shut down cleanly.")
            get_engine().dispose()
            get_engine.cache_clear()
            get_session_factory.cache_clear()
            _drop_isolated_database(database_url, database_name)
        finally:
            settings.database_url = original_settings_url
            get_engine.cache_clear()
            get_session_factory.cache_clear()

    result = {"database": "isolated-and-dropped", "seed": seed_result}
    if browser_smoke:
        result["browser_smoke"] = metrics
    elif load_test:
        result["load_test"] = metrics
    elif bootstrap_test:
        result["bootstrap_test"] = metrics
    else:
        result["evaluation"] = metrics
    if holdout_reference_audit is not None:
        result["holdout_reference_audit"] = holdout_reference_audit
    if not any(modes) and questions_path is not None:
        result["question_audit"] = question_audit
        if judging_split is not None and "evaluation" in result:
            result["evaluation"]["judging_split"] = judging_split
    elif not any(modes) and holdout_path is None:
        result["legacy_manifest_audit"] = question_audit
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", type=Path)
    parser.add_argument("--holdout", type=Path)
    parser.add_argument("--browser-smoke", action="store_true")
    parser.add_argument("--load-test", action="store_true")
    parser.add_argument("--bootstrap-test", action="store_true")
    parser.add_argument("--judging-split", choices=("tune", "check"))
    arguments = parser.parse_args()
    print(
        json.dumps(
            run(
                arguments.questions,
                holdout_path=arguments.holdout,
                browser_smoke=arguments.browser_smoke,
                load_test=arguments.load_test,
                bootstrap_test=arguments.bootstrap_test,
                judging_split=arguments.judging_split,
            ),
            ensure_ascii=False,
        )
    )
