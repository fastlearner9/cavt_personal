import argparse
import json
import math
import os
import re
import resource
import sys
import time
from pathlib import Path
from statistics import median
from typing import Any

from pydantic import SecretStr
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session

from app.ai.search_e5 import MultilingualE5QueryEmbeddingAdapter
from app.auth import document_access_condition
from app.config import BACKEND_DIR, settings
from app.database import get_engine, get_session_factory
from app.folder_import import _run_import, load_manifest
from app.models import Chunk, Document, User
from app.services.document_search import (
    DocumentSearchResult,
    DocumentSearchService,
)


CORPUS_ROOT = BACKEND_DIR.parent / "incoming" / "retrieval-v3-synthetic"
TUNING_PATH = BACKEND_DIR / "eval" / "retrieval_v3_tuning.jsonl"
SETUP_DATABASES = {
    "current": "cavt_retrieval_v3",
    "e0": "cavt_retrieval_v3_e0",
    "e1": "cavt_retrieval_v3_e1",
    "e3": "cavt_retrieval_v3_e3",
    "e5": "cavt_retrieval_v3_e5",
}
ROLE_USERS = {
    "staff": "cavt-staff",
    "reviewer": "cavt-reviewer",
}
SECTION_NUMBER = re.compile(r"(?<!\d)(\d{1,2}\.\d{1,2})(?!\d)")
VALID_DIRECTIONS = {"ar_to_ar", "en_to_en", "ar_to_en", "en_to_ar"}


class RankMetrics:
    def __init__(self) -> None:
        self.query_count = 0
        self.recall_at_1: list[float] = []
        self.recall_at_5: list[float] = []
        self.reciprocal_ranks: list[float] = []
        self.latencies_ms: list[float] = []
        self.leaked_hits = 0
        self.leak_checks = 0
        self.failure_stages: dict[str, str] = {}

    def add(
        self,
        *,
        question_id: str,
        ranking: list[str],
        expected: set[str],
        elapsed_ms: float,
        leaked_hits: int,
        leak_checks: int,
        document_ranking: list[str] | None = None,
    ) -> None:
        self.query_count += 1
        self.latencies_ms.append(elapsed_ms)
        self.leaked_hits += leaked_hits
        self.leak_checks += leak_checks
        if not expected:
            return

        self.recall_at_1.append(len(set(ranking[:1]) & expected) / len(expected))
        self.recall_at_5.append(len(set(ranking[:5]) & expected) / len(expected))
        first_rank = next(
            (
                rank
                for rank, result_id in enumerate(ranking, start=1)
                if result_id in expected
            ),
            None,
        )
        self.reciprocal_ranks.append(1 / first_rank if first_rank else 0.0)
        if len(set(ranking[:5]) & expected) == len(expected):
            return
        if not set(ranking[:20]) & expected:
            self.failure_stages[question_id] = "not_retrieved"
        elif not set(ranking[:5]) & expected:
            self.failure_stages[question_id] = (
                "wrong_evidence_selected"
                if document_ranking is not None
                and set(document_ranking[:20]) & expected
                else "ranked_too_low"
            )

    def summary(self) -> dict[str, Any]:
        latencies = sorted(self.latencies_ms)
        p95_index = max(0, math.ceil(0.95 * len(latencies)) - 1)
        return {
            "queries": self.query_count,
            "recall_at_1": (
                round(sum(self.recall_at_1) / len(self.recall_at_1), 4)
                if self.recall_at_1
                else None
            ),
            "recall_at_5": (
                round(sum(self.recall_at_5) / len(self.recall_at_5), 4)
                if self.recall_at_5
                else None
            ),
            "mrr": (
                round(sum(self.reciprocal_ranks) / len(self.reciprocal_ranks), 4)
                if self.reciprocal_ranks
                else None
            ),
            "leaks": self.leaked_hits,
            "leak_checks": self.leak_checks,
            "search_latency_ms": {
                "p50": round(median(latencies), 2) if latencies else None,
                "p95": round(latencies[p95_index], 2) if latencies else None,
            },
            "failure_stages": self.failure_stages,
        }


def _database_url(
    base_url: URL,
    configured_imported_url: SecretStr | None,
    setup: str,
) -> URL:
    target_database_name = SETUP_DATABASES.get(setup)
    if target_database_name is None:
        raise ValueError(f"Unknown retrieval corpus setup: {setup}")
    if not base_url.database:
        raise RuntimeError("DATABASE_URL must name the source database.")
    if base_url.drivername in {"postgres", "postgresql"}:
        base_url = base_url.set(drivername="postgresql+psycopg")
    if base_url.drivername != "postgresql+psycopg":
        raise RuntimeError("The corpus benchmark requires local PostgreSQL.")
    if (base_url.host or "").casefold() not in {
        "localhost",
        "127.0.0.1",
        "::1",
        "postgres",
    }:
        raise RuntimeError("The corpus benchmark database must be local.")

    target_url = base_url.set(database=target_database_name)
    if configured_imported_url is None:
        active_imported_url = base_url.set(
            database=f"{base_url.database}_imported"
        )
    else:
        active_imported_url = make_url(
            configured_imported_url.get_secret_value()
        )
        if active_imported_url.drivername in {"postgres", "postgresql"}:
            active_imported_url = active_imported_url.set(
                drivername="postgresql+psycopg"
            )
    if (
        target_url.host == base_url.host
        and target_url.port == base_url.port
        and target_url.database == base_url.database
    ) or (
        target_url.host == active_imported_url.host
        and target_url.port == active_imported_url.port
        and target_url.database == active_imported_url.database
    ):
        raise RuntimeError(
            "The retrieval benchmark database overlaps an active dataset."
        )
    if "sslmode" not in target_url.query:
        target_url = target_url.set(
            query={**target_url.query, "sslmode": "disable"}
        )
    return target_url


def _database_exists(base_url: URL, database_name: str) -> bool:
    admin_url = base_url.set(database="postgres")
    if "sslmode" not in admin_url.query:
        admin_url = admin_url.set(
            query={**admin_url.query, "sslmode": "disable"}
        )
    admin_engine = create_engine(
        admin_url,
        isolation_level="AUTOCOMMIT",
        hide_parameters=True,
    )
    try:
        with admin_engine.connect() as connection:
            return (
                connection.execute(
                    text(
                        "SELECT 1 FROM pg_database "
                        "WHERE datname = :database_name"
                    ),
                    {"database_name": database_name},
                ).scalar_one_or_none()
                is not None
            )
    finally:
        admin_engine.dispose()


def _existing_target_is_safe(
    target_url: URL,
    expected_records: set[tuple[str, str]],
) -> bool:
    engine = create_engine(
        target_url,
        pool_pre_ping=True,
        hide_parameters=True,
    )
    try:
        with engine.connect() as connection:
            has_documents = connection.execute(
                text("SELECT to_regclass('public.documents')")
            ).scalar_one_or_none()
            if has_documents is None:
                return True
            existing_records = set(
                connection.execute(
                    select(Document.source, Document.source_record_id)
                ).all()
            )
            return existing_records <= expected_records
    finally:
        engine.dispose()


def _load_tuning_questions() -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    with TUNING_PATH.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                questions.append(json.loads(line))
    if len(questions) != 60:
        raise RuntimeError("The v3 tuning set must contain 60 questions.")
    counts = {direction: 0 for direction in VALID_DIRECTIONS}
    for question in questions:
        direction = question.get("direction")
        if direction not in VALID_DIRECTIONS:
            raise RuntimeError("The v3 tuning set has an invalid direction.")
        if not question.get("expected_document_ids"):
            raise RuntimeError("Every v3 tuning question needs a target document.")
        if not question.get("expected_section_ids"):
            raise RuntimeError("Every v3 tuning question needs a target section.")
        counts[direction] += 1
    if set(counts.values()) != {15}:
        raise RuntimeError("The v3 tuning set must have 15 questions per direction.")
    return questions


def _rank_documents(
    results: list[DocumentSearchResult],
    document_info: dict[int, tuple[str | None, str | None, str | None]],
) -> list[str]:
    ranking: list[str] = []
    seen: set[str] = set()
    for result in results:
        info = document_info.get(result.document_id)
        if info is None:
            continue
        record_id, _family, _language = info
        if record_id is not None and record_id not in seen:
            ranking.append(record_id)
            seen.add(record_id)
    return ranking


def _rank_sections(
    results: list[DocumentSearchResult],
    document_info: dict[int, tuple[str | None, str | None, str | None]],
    chunk_locators: dict[int, str | None],
    target_languages: set[str],
) -> list[str]:
    ranking: list[str] = []
    seen: set[str] = set()
    for result in results:
        info = document_info.get(result.document_id)
        if info is None:
            continue
        _record_id, family, language = info
        if not family or language not in target_languages:
            continue
        locator = chunk_locators.get(result.chunk_id)
        section_numbers = (
            [locator] if locator else SECTION_NUMBER.findall(result.text)
        )
        for section_number in section_numbers:
            section_id = f"{family}/{section_number}"
            if section_id not in seen:
                ranking.append(section_id)
                seen.add(section_id)
    return ranking


def _new_metrics() -> dict[str, RankMetrics]:
    return {
        name: RankMetrics()
        for name in ("all", *sorted(VALID_DIRECTIONS))
    }


def _evaluate_questions(
    questions: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    metrics = {
        level: _new_metrics()
        for level in ("documents", "sections")
    }
    with Session(get_engine()) as session:
        users = {
            user.username: user
            for user in session.scalars(select(User)).all()
        }
        search_service = DocumentSearchService(
            session,
            MultilingualE5QueryEmbeddingAdapter(),
        )
        for question in questions:
            direction = question["direction"]
            username = ROLE_USERS.get(question.get("user"))
            user = users.get(username) if username else None
            if user is None:
                raise RuntimeError(
                    f"The benchmark account for {question.get('user')} is missing."
                )
            accessible_ids = set(
                session.scalars(
                    select(Document.id).where(
                        document_access_condition(user.id, "read")
                    )
                ).all()
            )
            started = time.perf_counter()
            results = search_service.search(
                question["query"],
                user_id=user.id,
                limit=20,
            )
            elapsed_ms = (time.perf_counter() - started) * 1000
            document_ids = {result.document_id for result in results}
            document_info = {
                document_id: (record_id, family, language)
                for document_id, record_id, family, language in session.execute(
                    select(
                        Document.id,
                        Document.source_record_id,
                        Document.family,
                        Document.language,
                    ).where(Document.id.in_(document_ids))
                ).all()
            }
            chunk_locators = {
                chunk_id: locator
                for chunk_id, locator in session.execute(
                    select(Chunk.id, Chunk.locator).where(
                        Chunk.id.in_(
                            {result.chunk_id for result in results}
                        )
                    )
                ).all()
            }
            leaked_hits = sum(
                result.document_id not in accessible_ids
                for result in results
            )
            document_ranking = _rank_documents(results, document_info)
            section_ranking = _rank_sections(
                results,
                document_info,
                chunk_locators,
                set(question["target_languages"]),
            )
            for level, ranking, expected in (
                (
                    "documents",
                    document_ranking,
                    set(question["expected_document_ids"]),
                ),
                (
                    "sections",
                    section_ranking,
                    set(question["expected_section_ids"]),
                ),
            ):
                for group in (metrics[level]["all"], metrics[level][direction]):
                    group.add(
                        question_id=question["id"],
                        ranking=ranking,
                        expected=expected,
                        elapsed_ms=elapsed_ms,
                        leaked_hits=leaked_hits,
                        leak_checks=len(results),
                        document_ranking=(
                            document_ranking if level == "sections" else None
                        ),
                    )
    return {
        level: {
            group: metric.summary()
            for group, metric in groups.items()
        }
        for level, groups in metrics.items()
    }


def _peak_memory_mib() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return peak / (1024 * 1024)
    return peak / 1024


def run(setup: str = "current") -> dict[str, Any]:
    if setup not in SETUP_DATABASES:
        raise ValueError(f"Unknown retrieval corpus setup: {setup}")
    if os.environ.get("HF_HUB_OFFLINE") != "1":
        raise RuntimeError("Corpus evaluation requires HF_HUB_OFFLINE=1.")
    if os.environ.get("TRANSFORMERS_OFFLINE") != "1":
        raise RuntimeError("Corpus evaluation requires TRANSFORMERS_OFFLINE=1.")
    if settings.database_url is None:
        raise RuntimeError("Corpus evaluation requires DATABASE_URL.")
    questions = _load_tuning_questions()
    rows, errors, unlisted = load_manifest(CORPUS_ROOT)
    if errors or unlisted or len(rows) != 24:
        raise RuntimeError("The generated corpus manifest is invalid.")

    expected_records = {(row.source, row.record_id) for row in rows}
    base_url = make_url(settings.database_url.get_secret_value())
    target_database_name = SETUP_DATABASES[setup]
    target_url = _database_url(
        base_url,
        settings.imported_database_url,
        setup,
    )
    if _database_exists(base_url, target_database_name) and not (
        _existing_target_is_safe(target_url, expected_records)
    ):
        raise RuntimeError(
            "The isolated benchmark database contains records outside this corpus; "
            "refusing to alter it."
        )

    original_state = (
        settings.cavt_dataset,
        settings.demo_mode,
        settings.imported_database_url,
        settings.imported_data_external_processing_approved,
        settings.gemini_enabled,
        settings.cross_language_search_enabled,
    )
    settings.cavt_dataset = "imported"
    settings.demo_mode = False
    settings.imported_database_url = SecretStr(
        target_url.render_as_string(hide_password=False)
    )
    settings.imported_data_external_processing_approved = False
    settings.gemini_enabled = False
    settings.cross_language_search_enabled = False
    get_engine.cache_clear()
    get_session_factory.cache_clear()
    try:
        import_report = _run_import(CORPUS_ROOT, dry_run=False)
        if import_report.failed or import_report.rows_without_permissions or (
            import_report.imported + import_report.skipped != len(rows)
        ):
            raise RuntimeError(
                "Corpus import did not complete cleanly: "
                + json.dumps(
                    {
                        "imported": import_report.imported,
                        "skipped": import_report.skipped,
                        "failed": import_report.failed,
                        "rows_without_permissions": (
                            import_report.rows_without_permissions
                        ),
                        "issues": import_report.issues,
                    },
                    ensure_ascii=False,
                )
            )
        metrics = _evaluate_questions(questions)
        return {
            "database": target_database_name,
            "setup": setup,
            "data_scope": "synthetic-only, imported by the folder importer",
            "import": {
                "imported": import_report.imported,
                "skipped": import_report.skipped,
                "failed": import_report.failed,
                "low_ocr_confidence_pages": import_report.low_ocr_confidence_pages,
                "rows_without_permissions": import_report.rows_without_permissions,
            },
            "question_count": len(questions),
            "metrics": metrics,
            "peak_memory_mib": round(_peak_memory_mib(), 2),
        }
    finally:
        if get_engine.cache_info().currsize:
            get_engine().dispose()
        get_engine.cache_clear()
        get_session_factory.cache_clear()
        (
            settings.cavt_dataset,
            settings.demo_mode,
            settings.imported_database_url,
            settings.imported_data_external_processing_approved,
            settings.gemini_enabled,
            settings.cross_language_search_enabled,
        ) = original_state


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--setup",
        choices=tuple(SETUP_DATABASES),
        default="current",
    )
    args = parser.parse_args()
    print(json.dumps(run(args.setup), ensure_ascii=False))
