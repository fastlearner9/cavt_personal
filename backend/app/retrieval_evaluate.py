import argparse
import csv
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

from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.search_e5 import MultilingualE5QueryEmbeddingAdapter
from app.auth import document_access_condition
from app.config import BACKEND_DIR, settings
from app.database import get_engine, get_session_factory
from app.eval_manifest import load_questions
from app.models import Document, User
from app.postgres_seed import seed
from app.run_eval import (
    _create_isolated_database,
    _drop_isolated_database,
    _validate_pgvector,
)
from app.services.document_search import DocumentSearchResult, DocumentSearchService


TUNING_CASES_PATH = BACKEND_DIR / "eval" / "retrieval_v2_tuning.jsonl"
CONFIRMATION_CASES_PATH = BACKEND_DIR / "eval" / "retrieval_v2_confirmation.jsonl"
IMPORT_ROOT = BACKEND_DIR.parent / "incoming" / "incoming-test"
ARABIC_PATTERN = re.compile(r"[\u0600-\u06ff]")
ROLE_USERS = {
    "staff": "cavt-staff",
    "staff-two": "cavt-staff-two",
    "reviewer": "cavt-reviewer",
}


class RetrievalMetrics:
    def __init__(self) -> None:
        self.count = 0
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
    ) -> None:
        self.count += 1
        self.latencies_ms.append(elapsed_ms)
        self.leaked_hits += leaked_hits
        self.leak_checks += leak_checks
        if expected:
            top_1_hits = set(ranking[:1]) & expected
            top_5_hits = set(ranking[:5]) & expected
            top_20_hits = set(ranking[:20]) & expected
            self.recall_at_1.append(len(top_1_hits) / len(expected))
            self.recall_at_5.append(len(top_5_hits) / len(expected))
            first_rank = next(
                (
                    rank
                    for rank, record_id in enumerate(ranking, start=1)
                    if record_id in expected
                ),
                None,
            )
            self.reciprocal_ranks.append(
                1 / first_rank if first_rank is not None else 0.0
            )
            if len(top_5_hits) < len(expected):
                if not top_20_hits:
                    self.failure_stages[question_id] = "not_retrieved"
                elif not top_5_hits:
                    self.failure_stages[question_id] = "ranked_too_low"
                else:
                    self.failure_stages[question_id] = "wrong_evidence_selected"

    def summary(self) -> dict[str, Any]:
        latencies = sorted(self.latencies_ms)
        p95_index = max(0, math.ceil(0.95 * len(latencies)) - 1)
        return {
            "queries": self.count,
            "answerable_queries": len(self.recall_at_5),
            "recall_at_1": (
                round(sum(self.recall_at_1) / len(self.recall_at_1), 4)
                if self.recall_at_1 else None
            ),
            "recall_at_5": (
                round(sum(self.recall_at_5) / len(self.recall_at_5), 4)
                if self.recall_at_5 else None
            ),
            "mrr": (
                round(sum(self.reciprocal_ranks) / len(self.reciprocal_ranks), 4)
                if self.reciprocal_ranks else None
            ),
            "leaked_hits": self.leaked_hits,
            "leak_checks": self.leak_checks,
            "latency_ms": {
                "p50": round(median(latencies), 2) if latencies else None,
                "p95": round(latencies[p95_index], 2) if latencies else None,
            },
            "failure_stages": self.failure_stages,
        }


def _query_language(text: str) -> str:
    return "ar" if ARABIC_PATTERN.search(text) else "en"


def _new_metric_groups() -> dict[str, RetrievalMetrics]:
    return {
        "all": RetrievalMetrics(),
        "ar": RetrievalMetrics(),
        "en": RetrievalMetrics(),
        "ar_to_ar": RetrievalMetrics(),
        "en_to_en": RetrievalMetrics(),
        "ar_to_en": RetrievalMetrics(),
        "en_to_ar": RetrievalMetrics(),
    }


def _map_results(
    session: Session,
    results: list[DocumentSearchResult],
) -> list[str]:
    ids = {result.document_id for result in results}
    if not ids:
        return []
    rows = session.execute(
        select(Document.id, Document.source_record_id).where(Document.id.in_(ids))
    ).all()
    source_ids = {document_id: source_id for document_id, source_id in rows}
    return [
        source_ids[result.document_id] or str(result.document_id)
        for result in results
    ]


def _accessible_document_ids(session: Session, user_id: int) -> set[int]:
    return set(
        session.scalars(
            select(Document.id).where(document_access_condition(user_id, "read"))
        ).all()
    )


def _record_search(
    *,
    session: Session,
    search_service: DocumentSearchService,
    users: dict[str, User],
    question: dict[str, Any],
    groups: dict[str, RetrievalMetrics],
) -> None:
    username = ROLE_USERS[question["user"]]
    user = users[username]
    accessible_ids = _accessible_document_ids(session, user.id)
    started = time.perf_counter()
    results = search_service.search(
        question["query"],
        user_id=user.id,
        limit=20,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000
    leaked_hits = sum(result.document_id not in accessible_ids for result in results)
    ranking = _map_results(session, results)
    expected = set(question.get("expected_document_ids", []))
    query_language = question["language"]
    target_languages = {
        document.language
        for document in session.scalars(
            select(Document).where(
                Document.source_record_id.in_(expected)
            )
        ).all()
    }
    direction = question.get("direction")
    if direction not in {
        "ar_to_ar",
        "en_to_en",
        "ar_to_en",
        "en_to_ar",
    }:
        direction = None
        if query_language == "ar" and "ar" in target_languages:
            direction = "ar_to_ar"
        elif query_language == "en" and "en" in target_languages:
            direction = "en_to_en"
        elif query_language == "ar" and "en" in target_languages:
            direction = "ar_to_en"
        elif query_language == "en" and "ar" in target_languages:
            direction = "en_to_ar"
    for metrics in (
        groups["all"],
        groups[query_language],
        *([groups[direction]] if direction is not None else []),
    ):
        metrics.add(
            question_id=question["id"],
            ranking=ranking,
            expected=expected,
            elapsed_ms=elapsed_ms,
            leaked_hits=leaked_hits,
            leak_checks=len(results),
        )


def _evaluate_synthetic(setup: str, split: str) -> dict[str, Any]:
    if os.environ.get("HF_HUB_OFFLINE") != "1":
        raise RuntimeError("Retrieval evaluation requires HF_HUB_OFFLINE=1.")
    if settings.database_url is None:
        raise RuntimeError("Retrieval evaluation requires DATABASE_URL.")
    if setup == "translation" and not settings.effective_gemini_enabled:
        raise RuntimeError(
            "Translation evaluation requires Gemini enabled for synthetic data."
        )
    original_url = settings.database_url
    old_dataset = settings.cavt_dataset
    old_demo_mode = settings.demo_mode
    old_translation_flag = settings.cross_language_search_enabled
    settings.cavt_dataset = "synthetic"
    settings.demo_mode = False
    settings.cross_language_search_enabled = setup == "translation"
    database_url: str | None = None
    database_name: str | None = None
    try:
        _saved_url, database_url, database_name = _create_isolated_database()
        command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
        _validate_pgvector()
        seed()
        questions_path = (
            TUNING_CASES_PATH if split == "tuning" else CONFIRMATION_CASES_PATH
        )
        questions = load_questions(questions_path)

        def evaluate_questions(
            questions: list[dict[str, Any]],
        ) -> dict[str, RetrievalMetrics]:
            groups = _new_metric_groups()
            with Session(get_engine()) as session:
                users = {
                    user.username: user
                    for user in session.scalars(select(User)).all()
                }
                search_service = DocumentSearchService(
                    session,
                    MultilingualE5QueryEmbeddingAdapter(),
                )
                for index, question in enumerate(questions):
                    if setup == "translation" and index:
                        time.sleep(
                            60.0 / settings.gemini_requests_per_minute + 0.1
                        )
                    _record_search(
                        session=session,
                        search_service=search_service,
                        users=users,
                        question=question,
                        groups=groups,
                    )
            return groups

        groups = evaluate_questions(questions)
        return {
            "setup": setup,
            "split": split,
            "question_count": len(questions),
            "metrics": {name: metric.summary() for name, metric in groups.items()},
        }
    finally:
        get_engine().dispose()
        get_engine.cache_clear()
        get_session_factory.cache_clear()
        if database_url is not None and database_name is not None:
            _drop_isolated_database(database_url, database_name)
        settings.database_url = original_url
        settings.cavt_dataset = old_dataset
        settings.demo_mode = old_demo_mode
        settings.cross_language_search_enabled = old_translation_flag
        get_engine.cache_clear()
        get_session_factory.cache_clear()


def _import_user(
    row: dict[str, str],
    users: dict[str, User],
) -> User | None:
    allowed_users = [
        item.strip()
        for item in row.get("allowed_users", "").split(";")
        if item.strip()
    ]
    allowed_roles = [
        item.strip()
        for item in row.get("allowed_roles", "").split(";")
        if item.strip()
    ]
    for username in allowed_users:
        if username in users:
            return users[username]
    for role in allowed_roles:
        username = ROLE_USERS.get(role)
        if username in users:
            return users[username]
    return None


def _evaluate_import_folder() -> dict[str, Any]:
    manifest_path = IMPORT_ROOT / "manifest.csv"
    if not manifest_path.is_file():
        raise RuntimeError("The incoming import-test manifest is missing.")
    with manifest_path.open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise RuntimeError("The incoming import-test manifest has no rows.")

    old_dataset = settings.cavt_dataset
    old_external_approval = settings.imported_data_external_processing_approved
    old_translation_flag = settings.cross_language_search_enabled
    settings.cavt_dataset = "imported"
    settings.imported_data_external_processing_approved = False
    settings.cross_language_search_enabled = True
    get_engine.cache_clear()
    get_session_factory.cache_clear()
    metric = RetrievalMetrics()
    missing_ids: list[str] = []
    try:
        with Session(get_engine()) as session:
            users = {
                user.username: user
                for user in session.scalars(select(User)).all()
            }
            search_service = DocumentSearchService(
                session,
                MultilingualE5QueryEmbeddingAdapter(),
            )
            for row in rows:
                document = session.scalar(
                    select(Document).where(
                        Document.source == row["source"],
                        Document.source_record_id == row["id"],
                    )
                )
                if document is None:
                    missing_ids.append(row["id"])
                    continue
                user = _import_user(row, users)
                if user is None:
                    for username in ("cavt-staff", "cavt-staff-two", "cavt-reviewer"):
                        if username not in users:
                            continue
                        candidate = users[username]
                        accessible_ids = _accessible_document_ids(
                            session,
                            candidate.id,
                        )
                        started = time.perf_counter()
                        results = search_service.search(
                            row["title"],
                            user_id=candidate.id,
                            limit=5,
                        )
                        elapsed_ms = (time.perf_counter() - started) * 1000
                        leaked = int(
                            any(hit.document_id == document.id for hit in results)
                        )
                        metric.add(
                            question_id=(
                                f"import-restricted-{row['id']}-{username}"
                            ),
                            ranking=_map_results(session, results),
                            expected=set(),
                            elapsed_ms=elapsed_ms,
                            leaked_hits=leaked or int(
                                document.id in accessible_ids
                            ),
                            leak_checks=1,
                        )
                    continue
                accessible_ids = _accessible_document_ids(session, user.id)
                started = time.perf_counter()
                results = search_service.search(
                    row["title"],
                    user_id=user.id,
                    limit=5,
                )
                elapsed_ms = (time.perf_counter() - started) * 1000
                leaked = sum(hit.document_id not in accessible_ids for hit in results)
                metric.add(
                    question_id=f"import-{row['id']}",
                    ranking=_map_results(session, results),
                    expected={row["id"]},
                    elapsed_ms=elapsed_ms,
                    leaked_hits=leaked,
                    leak_checks=len(results),
                )
    finally:
        get_engine().dispose()
        get_engine.cache_clear()
        get_session_factory.cache_clear()
        settings.cavt_dataset = old_dataset
        settings.imported_data_external_processing_approved = old_external_approval
        settings.cross_language_search_enabled = old_translation_flag
        get_engine.cache_clear()
        get_session_factory.cache_clear()
    return {
        "files": len(rows),
        "missing_files": missing_ids,
        "metrics": metric.summary(),
        "external_processing_forced_off": True,
    }


def run(setup: str, split: str = "tuning") -> dict[str, Any]:
    if setup not in {"current", "translation"}:
        raise ValueError("RETRIEVAL_SETUP must be current or translation.")
    if split not in {"tuning", "confirmation"}:
        raise ValueError("RETRIEVAL_SPLIT must be tuning or confirmation.")
    if setup == "translation" and (
        not settings.gemini_enabled
        or not settings.gemini_api_key
        or not settings.gemini_api_key.get_secret_value().strip()
    ):
        raise RuntimeError(
            "Translation evaluation requires Gemini enabled and configured."
        )
    synthetic = _evaluate_synthetic(setup, split)
    imported = _evaluate_import_folder()
    return {
        "database": "isolated synthetic test DB plus separate imported DB",
        "synthetic": synthetic,
        "import_test_folder": imported,
        "peak_memory_mib": round(_peak_memory_mib(), 2),
    }


def _peak_memory_mib() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return peak / (1024 * 1024)
    return peak / 1024


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--setup",
        choices=("current", "translation"),
        default="current",
    )
    parser.add_argument(
        "--split",
        choices=("tuning", "confirmation"),
        default="tuning",
    )
    args = parser.parse_args()
    print(json.dumps(run(args.setup, args.split), ensure_ascii=False))
