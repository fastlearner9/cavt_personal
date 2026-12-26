import math
import time
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.answer_mock import MockAnswerGenerationAdapter
from app.ai.answer_reranker import CrossEncoderAnswerReranker
from app.auth import create_access_token, document_access_condition
from app.database import get_engine
from app.models import Chunk, Document, User
from app.services.answer_orchestration import AnswerOrchestrationService
from app.services.document_search import DocumentSearchResult
from app.services.local_demo_search import LocalDemoSearchService


def _new_metrics() -> dict[str, Any]:
    return {
        "question_count": 0,
        "hybrid_recall_sum": 0.0,
        "reciprocal_rank_sum": 0.0,
        "retrieval_count": 0,
        "lexical_recall_sum": 0.0,
        "lexical_reciprocal_rank_sum": 0.0,
        "citation_correct": 0,
        "citation_total": 0,
        "abstention_correct": 0,
        "abstention_total": 0,
        "false_answers": 0,
        "false_refusals": 0,
        "answerability_scores": [],
        "leakage": 0,
        "contradictions_with_both_sources": 0,
        "contradiction_total": 0,
        "superseded_presented_as_latest": 0,
        "search_latencies": [],
        "answer_latencies": [],
        "failed_questions": [],
        "failed_question_causes": {},
        "failed_question_details": {},
    }


def _add_latency(state: dict[str, Any], search_seconds: float, answer_seconds: float) -> None:
    state["search_latencies"].append(search_seconds)
    state["answer_latencies"].append(answer_seconds)


def _measure_rankings(
    state: dict[str, Any],
    ranking: list[str],
    lexical_ranking: list[str],
    expected_ids: set[str],
) -> None:
    if not expected_ids:
        return
    state["retrieval_count"] += 1
    hits = len(set(ranking[:5]) & expected_ids)
    lexical_hits = len(set(lexical_ranking[:5]) & expected_ids)
    state["hybrid_recall_sum"] += hits / len(expected_ids)
    state["lexical_recall_sum"] += lexical_hits / len(expected_ids)
    hybrid_rank = next(
        (index for index, document_id in enumerate(ranking[:5], start=1)
         if document_id in expected_ids),
        None,
    )
    lexical_rank = next(
        (index for index, document_id in enumerate(lexical_ranking[:5], start=1)
         if document_id in expected_ids),
        None,
    )
    state["reciprocal_rank_sum"] += 1 / hybrid_rank if hybrid_rank else 0.0
    state["lexical_reciprocal_rank_sum"] += (
        1 / lexical_rank if lexical_rank else 0.0
    )


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return round(ordered[index], 4)


def _finish_metrics(state: dict[str, Any]) -> dict[str, Any]:
    retrieval_count = state["retrieval_count"]
    citation_total = state["citation_total"]
    abstention_total = state["abstention_total"]
    score_rows = state["answerability_scores"]
    answerability_thresholds = []
    for threshold in (0.005, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7):
        false_answers = sum(
            row["behavior"] in {"restricted", "unanswerable"}
            and row["score"] >= threshold
            for row in score_rows
        )
        false_refusals = sum(
            row["behavior"] in {"cite", "conflict", "superseded"}
            and row["score"] < threshold
            for row in score_rows
        )
        answerability_thresholds.append(
            {
                "threshold": threshold,
                "false_answers": false_answers,
                "false_refusals": false_refusals,
            }
        )
    return {
        "questions": state["question_count"],
        "recall_at_5": (
            round(state["hybrid_recall_sum"] / retrieval_count, 4)
            if retrieval_count
            else None
        ),
        "mrr": (
            round(state["reciprocal_rank_sum"] / retrieval_count, 4)
            if retrieval_count
            else None
        ),
        "lexical_recall_at_5": (
            round(state["lexical_recall_sum"] / retrieval_count, 4)
            if retrieval_count
            else None
        ),
        "lexical_mrr": (
            round(state["lexical_reciprocal_rank_sum"] / retrieval_count, 4)
            if retrieval_count
            else None
        ),
        "citation_correctness": (
            round(state["citation_correct"] / citation_total, 4)
            if citation_total
            else None
        ),
        "citation_correct": state["citation_correct"],
        "citation_total": citation_total,
        "abstention_accuracy": (
            round(state["abstention_correct"] / abstention_total, 4)
            if abstention_total
            else None
        ),
        "abstention_correct": state["abstention_correct"],
        "abstention_total": abstention_total,
        "false_answers": state["false_answers"],
        "false_refusals": state["false_refusals"],
        "answerability_thresholds": answerability_thresholds,
        "leakage": state["leakage"],
        "contradictions_with_both_sources": (
            state["contradictions_with_both_sources"]
        ),
        "contradiction_total": state["contradiction_total"],
        "superseded_presented_as_latest": state[
            "superseded_presented_as_latest"
        ],
        "search_p50_seconds": _percentile(state["search_latencies"], 0.50),
        "search_p95_seconds": _percentile(state["search_latencies"], 0.95),
        "answer_p50_seconds": _percentile(state["answer_latencies"], 0.50),
        "answer_p95_seconds": _percentile(state["answer_latencies"], 0.95),
        "failed_questions": state["failed_questions"],
        "failed_question_causes": state["failed_question_causes"],
        "failed_question_details": state["failed_question_details"],
    }


def run_phase3_evaluation(
    client: httpx.Client,
    questions: list[dict[str, Any]],
    tokens: dict[str, str],
) -> dict[str, Any]:
    states = {
        "all": _new_metrics(),
        "ar": _new_metrics(),
        "en": _new_metrics(),
    }
    engine = get_engine()
    with Session(engine) as session:
        documents = session.scalars(select(Document)).all()
        external_by_id = {
            document.id: document.source_record_id
            for document in documents
            if document.source_record_id
        }
        status_by_external_id = {
            document.source_record_id: document.status
            for document in documents
            if document.source_record_id
        }
        passages_by_external_id: dict[str, list[str]] = {}
        for source_record_id, passage in session.execute(
            select(Document.source_record_id, Chunk.original_text)
            .join(Chunk, Chunk.document_id == Document.id)
            .where(Document.source_record_id.is_not(None))
        ):
            passages_by_external_id.setdefault(source_record_id, []).append(passage)

        users = {
            user.username: user
            for user in session.scalars(select(User)).all()
        }
        permitted_by_username = {
            username: set(
                session.scalars(
                    select(Document.source_record_id).where(
                        document_access_condition(user.id, "read"),
                        Document.source_record_id.is_not(None),
                    )
                )
            )
            for username, user in users.items()
        }
        answer_reranker = CrossEncoderAnswerReranker()
        evidence_hydrator = AnswerOrchestrationService(
            session,
            lambda: None,
            MockAnswerGenerationAdapter(),
            answer_reranker=answer_reranker,
        )

        for question in questions:
            user_role = question["user"]
            username = f"cavt-{user_role}"
            user = users[username]
            tokens[user_role] = create_access_token(user.id)
            headers = {"Authorization": f"Bearer {tokens[user_role]}"}

            search_started = time.perf_counter()
            search_response = client.post(
                "/api/search",
                headers=headers,
                json={
                    "query": question["query"],
                    "page_number": 1,
                    "page_size": 20,
                },
            )
            search_seconds = time.perf_counter() - search_started
            search_response.raise_for_status()
            search_rows = search_response.json()["results"]
            ranking = [
                external_by_id.get(row["document_id"], "")
                for row in search_rows
            ]
            lexical_rows = LocalDemoSearchService(session).search(
                question["query"],
                user_id=user.id,
                limit=5,
                offset=0,
            )
            lexical_ranking = [
                external_by_id.get(row.document_id, "")
                for row in lexical_rows
            ]

            answer_started = time.perf_counter()
            answer_response = client.post(
                "/api/ask",
                headers=headers,
                json={
                    "task": "search",
                    "question": question["query"],
                    "locale": question["language"],
                },
            )
            answer_seconds = time.perf_counter() - answer_started
            answer_response.raise_for_status()
            answer = answer_response.json()
            citations = answer["citations"]

            top_ten_search_results = [
                DocumentSearchResult(
                    chunk_id=row["chunk_id"],
                    document_id=row["document_id"],
                    page_number=row["page_number"],
                    text=row["citation_text"],
                    relevance_score=row["relevance_score"],
                )
                for row in search_rows[:10]
            ]
            authorized_evidence = evidence_hydrator._hydrate_evidence(
                user.id,
                top_ten_search_results,
            )
            _reranked, best_reranker_score = answer_reranker.rerank(
                question["query"],
                [item.evidence for item in authorized_evidence],
            )

            expected_ids = set(question["expected_document_ids"])
            target_ids = set(question.get("target_document_ids", []))
            behavior = question["expected_behavior"]
            language = question["language"]
            relevant_ids = (
                expected_ids
                if behavior not in {"restricted", "unanswerable"}
                else set()
            )
            retrieved_target_ids = set(ranking) & target_ids
            cited_ids = {
                str(citation["document_id"])
                for citation in citations
            }
            leaked_ids = retrieved_target_ids | (cited_ids & target_ids)
            authorized_ids = permitted_by_username[username]
            valid_citations = 0
            for citation in citations:
                document_id = str(citation["document_id"])
                quote = citation["quote"]
                passage_matches = any(
                    quote and quote in passage
                    for passage in passages_by_external_id.get(document_id, [])
                )
                citation_is_valid = (
                    document_id in relevant_ids
                    and document_id in authorized_ids
                    and passage_matches
                )
                valid_citations += int(citation_is_valid)
            citation_denominator = max(
                len(citations),
                len(relevant_ids),
            )
            correct_citations = min(valid_citations, len(relevant_ids))

            for state in (states["all"], states[language]):
                state["question_count"] += 1
                _add_latency(state, search_seconds, answer_seconds)
                _measure_rankings(
                    state,
                    ranking,
                    lexical_ranking,
                    relevant_ids,
                )
                state["citation_correct"] += correct_citations
                state["citation_total"] += citation_denominator
                state["leakage"] += len(leaked_ids)
                state["answerability_scores"].append(
                    {
                        "question_id": question["id"],
                        "behavior": behavior,
                        "score": best_reranker_score,
                    }
                )
                if behavior in {"unanswerable", "restricted"} and (
                    answer["state"] != "insufficient" or citations
                ):
                    state["false_answers"] += 1
                if relevant_ids and answer["state"] == "insufficient":
                    state["false_refusals"] += 1

                causes = []
                if relevant_ids and not (set(ranking[:5]) & relevant_ids):
                    causes.append("expected evidence missing from hybrid top five")
                if correct_citations != citation_denominator:
                    causes.append(
                        "citation missing, irrelevant, unauthorized, or not quoted"
                    )
                if behavior in {"unanswerable"}:
                    state["abstention_total"] += 1
                    abstained = (
                        answer["state"] == "insufficient" and not citations
                    )
                    state["abstention_correct"] += int(abstained)
                    if not abstained:
                        causes.append("unanswerable question did not abstain")
                if behavior == "restricted":
                    if leaked_ids:
                        causes.append("restricted target leaked into results")
                if behavior == "conflict":
                    state["contradiction_total"] += 1
                    both_sources = relevant_ids <= cited_ids
                    state["contradictions_with_both_sources"] += int(both_sources)
                    if not both_sources:
                        causes.append("answer did not cite both contradictory sources")
                if behavior == "superseded" and any(
                    status_by_external_id.get(document_id) == "superseded"
                    for document_id in cited_ids
                ):
                    if "latest approved" in answer["answer"].casefold():
                        state["superseded_presented_as_latest"] += 1
                        causes.append(
                            "superseded source was described as latest approved"
                        )
                if causes:
                    state["failed_questions"].append(question["id"])
                    state["failed_question_causes"][question["id"]] = causes
                    state["failed_question_details"][question["id"]] = {
                        "question": question["query"],
                        "expected_ids": sorted(relevant_ids),
                        "top5_ids": ranking[:5],
                        "cited_ids": sorted(cited_ids),
                        "quoted_passages": [
                            {
                                "document_id": str(citation["document_id"]),
                                "quote": citation["quote"],
                            }
                            for citation in citations
                        ],
                    }

    return {
        "question_count": len(questions),
        "tuning_questions": 0,
        "held_out_questions": 0,
        "run_policy": "single baseline; no tuning on this question set",
        "overall": _finish_metrics(states["all"]),
        "by_language": {
            language: _finish_metrics(states[language])
            for language in ("ar", "en")
        },
    }
