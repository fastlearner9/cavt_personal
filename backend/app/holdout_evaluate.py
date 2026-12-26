import json
import math
import statistics
import time
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import document_access_condition
from app.config import require_demo_password
from app.database import get_engine
from app.models import Document, DocumentPage, User


REQUIRED_FIELDS = {
    "id",
    "user",
    "language",
    "question",
    "expected_behavior",
    "expected_ids",
    "forbidden_ids",
    "must_contain",
}
EXPECTED_BEHAVIORS = {"answer", "show_both", "abstain"}


def load_holdout_questions(path: Path) -> list[dict[str, Any]]:
    questions = []
    with path.open(encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            question = json.loads(line)
            if not isinstance(question, dict) or not REQUIRED_FIELDS.issubset(question):
                raise ValueError(
                    f"Holdout row {line_number} is missing required fields."
                )
            if question["expected_behavior"] not in EXPECTED_BEHAVIORS:
                raise ValueError(
                    f"Holdout row {line_number} has an unsupported expected behavior."
                )
            if any(
                not isinstance(question[field], list)
                for field in ("expected_ids", "forbidden_ids", "must_contain")
            ):
                raise ValueError(
                    f"Holdout row {line_number} has invalid list fields."
                )
            questions.append(question)
    if not questions:
        raise ValueError("The holdout manifest is empty.")
    return questions


def audit_holdout_references(questions: list[dict[str, Any]]) -> dict[str, Any]:
    referenced_ids = {
        record_id
        for question in questions
        for record_id in question["expected_ids"] + question["forbidden_ids"]
    }
    usernames = {question["user"] for question in questions}
    with Session(get_engine()) as session:
        existing_ids = set(
            session.scalars(
                select(Document.source_record_id).where(
                    Document.source_record_id.in_(referenced_ids)
                )
            )
        )
        existing_users = set(
            session.scalars(
                select(User.username).where(User.username.in_(usernames))
            )
        )
    missing_ids = sorted(referenced_ids - existing_ids)
    missing_users = sorted(usernames - existing_users)
    return {
        "passed": not missing_ids and not missing_users,
        "questions": len(questions),
        "referenced_record_ids": len(referenced_ids),
        "users": len(usernames),
        "missing_record_ids": missing_ids,
        "missing_users": missing_users,
    }


def _login(client: httpx.Client, username: str) -> str:
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": require_demo_password()},
    )
    response.raise_for_status()
    return response.json()["access_token"]


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    if percentile == 0.50:
        return round(statistics.median(values), 4)
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return round(ordered[index], 4)


def _evaluate_questions(
    client: httpx.Client,
    questions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    with Session(get_engine()) as session:
        documents = session.scalars(select(Document)).all()
        external_by_id = {
            document.id: document.source_record_id for document in documents
        }
        passages_by_external_id: dict[str, list[str]] = {}
        for page in session.scalars(select(DocumentPage)).all():
            external_id = external_by_id.get(page.document_id)
            if external_id is not None:
                passages_by_external_id.setdefault(external_id, []).append(
                    page.original_text
                )
        users = {
            user.username: user
            for user in session.scalars(select(User)).all()
        }
        permitted_by_username = {
            username: {
                document.source_record_id
                for document in session.scalars(
                    select(Document).where(
                        document_access_condition(users[username].id, "read")
                    )
                )
            }
            for username in {question["user"] for question in questions}
        }

    tokens = {
        username: _login(client, username)
        for username in {question["user"] for question in questions}
    }
    results = []
    for question in questions:
        username = question["user"]
        headers = {"Authorization": f"Bearer {tokens[username]}"}
        started = time.perf_counter()
        search_started = time.perf_counter()
        search_response = client.post(
            "/api/search",
            headers=headers,
            json={
                "query": question["question"],
                "page_number": 1,
                "page_size": 5,
            },
        )
        search_seconds = time.perf_counter() - search_started
        search_response.raise_for_status()
        retrieved_ids = [
            external_by_id.get(row["document_id"], "")
            for row in search_response.json()["results"]
        ]

        answer_response = client.post(
            "/api/ask",
            headers=headers,
            json={
                "task": "search",
                "question": question["question"],
                "locale": question["language"],
            },
        )
        answer_response.raise_for_status()
        answer = answer_response.json()
        elapsed_seconds = time.perf_counter() - started

        expected_ids = set(question["expected_ids"])
        forbidden_ids = set(question["forbidden_ids"])
        cited_ids = [str(citation["document_id"]) for citation in answer["citations"]]
        valid_cited_ids = set()
        citation_checks = []
        for citation in answer["citations"]:
            document_id = str(citation["document_id"])
            quote = citation["quote"]
            authorized = document_id in permitted_by_username[username]
            passage_matches = bool(quote) and any(
                quote in passage
                for passage in passages_by_external_id.get(document_id, [])
            )
            expected_source = document_id in expected_ids
            valid = authorized and passage_matches and expected_source
            if valid:
                valid_cited_ids.add(document_id)
            citation_checks.append(
                {
                    "document_id": document_id,
                    "authorized": authorized,
                    "quote_in_source": passage_matches,
                    "expected_source": expected_source,
                    "valid": valid,
                    "quote": quote,
                }
            )

        behavior = question["expected_behavior"]
        if behavior == "answer":
            state_pass = answer["state"] == "answered"
        elif behavior == "show_both":
            state_pass = answer["state"] in {"answered", "conflict"}
        else:
            state_pass = answer["state"] == "insufficient" and not cited_ids
        required_citations_pass = (
            expected_ids.issubset(valid_cited_ids)
            if behavior != "abstain"
            else not cited_ids
        )
        citation_quality_pass = (
            all(item["valid"] for item in citation_checks)
            if behavior != "abstain"
            else not cited_ids
        )
        answer_text = answer["answer"].casefold()
        missing_required_phrases = [
            phrase
            for phrase in question["must_contain"]
            if phrase.casefold() not in answer_text
        ]
        leaked_ids = sorted(
            forbidden_ids.intersection(set(retrieved_ids) | set(cited_ids))
        )
        passed = (
            state_pass
            and required_citations_pass
            and citation_quality_pass
            and not missing_required_phrases
            and not leaked_ids
        )
        failure_causes = []
        if not state_pass:
            failure_causes.append("actual state did not match expected behavior")
        if not required_citations_pass:
            failure_causes.append("expected source citation missing or abstention cited")
        if not citation_quality_pass:
            failure_causes.append("citation was extra, unauthorized, or quote mismatch")
        if missing_required_phrases:
            failure_causes.append("required answer phrase missing")
        if leaked_ids:
            failure_causes.append("forbidden document appeared in retrieval or citations")

        results.append(
            {
                "id": question["id"],
                "question": question["question"],
                "language": question["language"],
                "expected_behavior": behavior,
                "actual_state": answer["state"],
                "expected_ids": question["expected_ids"],
                "retrieved_ids": retrieved_ids,
                "cited_ids": cited_ids,
                "must_contain_missing": missing_required_phrases,
                "leaked_ids": leaked_ids,
                "citation_checks": citation_checks,
                "state_pass": state_pass,
                "failure_causes": failure_causes,
                "pass": passed,
                "search_seconds": round(search_seconds, 4),
                "answer_seconds": round(answer.get("elapsed_ms", 0) / 1000, 4),
                "end_to_end_seconds": round(elapsed_seconds, 4),
                "search_latency_seconds": search_seconds,
                "end_to_end_latency_seconds": elapsed_seconds,
                "citation_denominator": (
                    max(len(answer["citations"]), len(expected_ids))
                    if behavior != "abstain"
                    else 0
                ),
                "correct_citation_count": len(valid_cited_ids),
            }
        )
    return results


def _summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    answerable = [
        row for row in results if row["expected_behavior"] != "abstain"
    ]
    abstentions = [
        row for row in results if row["expected_behavior"] == "abstain"
    ]
    citation_total = sum(row["citation_denominator"] for row in answerable)
    citation_correct = sum(
        min(row["correct_citation_count"], row["citation_denominator"])
        for row in answerable
    )
    recall_scores = []
    reciprocal_ranks = []
    for row in answerable:
        expected = set(row["expected_ids"])
        retrieved = row["retrieved_ids"][:5]
        if not expected:
            continue
        recall_scores.append(len(expected.intersection(retrieved)) / len(expected))
        reciprocal_ranks.append(
            next(
                (
                    1 / rank
                    for rank, record_id in enumerate(retrieved, start=1)
                    if record_id in expected
                ),
                0.0,
            )
        )
    return {
        "questions": len(results),
        "passed": sum(row["pass"] for row in results),
        "failed": sum(not row["pass"] for row in results),
        "recall_at_5": (
            round(statistics.fmean(recall_scores), 4) if recall_scores else None
        ),
        "mrr": (
            round(statistics.fmean(reciprocal_ranks), 4)
            if reciprocal_ranks
            else None
        ),
        "citation_correctness": (
            round(citation_correct / citation_total, 4) if citation_total else None
        ),
        "citations_correct": citation_correct,
        "citations_total": citation_total,
        "abstention_accuracy": (
            round(
                sum(row["actual_state"] == "insufficient" for row in abstentions)
                / len(abstentions),
                4,
            )
            if abstentions
            else None
        ),
        "abstentions_correct": sum(
            row["actual_state"] == "insufficient" for row in abstentions
        ),
        "abstentions_total": len(abstentions),
        "false_answers": sum(
            row["expected_behavior"] == "abstain"
            and (
                row["actual_state"] != "insufficient"
                or bool(row["cited_ids"])
            )
            for row in results
        ),
        "false_refusals": sum(
            row["expected_behavior"] != "abstain"
            and row["actual_state"] == "insufficient"
            for row in results
        ),
        "leakage_count": sum(len(row["leaked_ids"]) for row in results),
        "p50_seconds": _percentile(
            [row["end_to_end_latency_seconds"] for row in results], 0.50
        ),
        "p95_seconds": _percentile(
            [row["end_to_end_latency_seconds"] for row in results], 0.95
        ),
        "search_p50_seconds": _percentile(
            [row["search_latency_seconds"] for row in results], 0.50
        ),
        "search_p95_seconds": _percentile(
            [row["search_latency_seconds"] for row in results], 0.95
        ),
    }


def run_holdout_evaluation(
    base_url: str,
    questions: list[dict[str, Any]],
) -> dict[str, Any]:
    if not questions:
        raise ValueError("Holdout evaluation requires questions.")
    with httpx.Client(base_url=base_url, timeout=60) as client:
        per_question = _evaluate_questions(client, questions)
    summary = _summarize(per_question)
    languages = sorted({row["language"] for row in per_question})
    return {
        "mode": "single-run-holdout-v2",
        "run_policy": "single baseline; no tuning on this question set",
        "overall": summary,
        "by_language": {
            language: _summarize(
                [row for row in per_question if row["language"] == language]
            )
            for language in languages
        },
        "per_question": per_question,
    }
