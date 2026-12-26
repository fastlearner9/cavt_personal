import json
import statistics
import time

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import require_demo_password

from app.config import settings
from app.database import get_engine
from app.evaluate import build_questions
from app.models import Document, User
from app.phase3_live_evaluate import run_phase3_evaluation
from app.services.local_demo_search import LocalDemoSearchService


def _login(client: httpx.Client, username: str) -> str:
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": require_demo_password()},
    )
    response.raise_for_status()
    return response.json()["access_token"]


def _mrr(rankings: list[list[str]], expected: list[list[str]]) -> float:
    reciprocal_ranks = []
    for ranking, wanted in zip(rankings, expected):
        if not wanted:
            continue
        rr = 0.0
        for index, document_id in enumerate(ranking[:5], start=1):
            if document_id in wanted:
                rr = 1 / index
                break
        reciprocal_ranks.append(rr)
    return statistics.fmean(reciprocal_ranks) if reciprocal_ranks else 0.0


def run_live(
    base_url: str = "http://127.0.0.1:8765",
    *,
    questions: list[dict] | None = None,
) -> dict:
    if settings.demo_mode:
        raise RuntimeError("Live evaluation refuses DEMO_MODE=true.")
    phase3_questions = questions
    questions = questions or build_questions()
    if phase3_questions is not None:
        with httpx.Client(base_url=base_url, timeout=60) as client:
            tokens = {
                "staff": _login(client, "cavt-staff"),
                "staff-two": _login(client, "cavt-staff-two"),
                "reviewer": _login(client, "cavt-reviewer"),
            }
            return {
                "mode": "live-postgresql-e5-phase3",
                **run_phase3_evaluation(client, phase3_questions, tokens),
            }

    tune = [question for question in questions if not question["held_out"]]
    held_out = [question for question in questions if question["held_out"]]
    results = {
        "mode": "live-postgresql-e5",
        "total": len(questions),
        "tuning": len(tune),
        "held_out": len(held_out),
        "tuning_metrics": None,
        "held_out_metrics": None,
    }

    with httpx.Client(base_url=base_url, timeout=60) as client:
        tokens = {
            "staff": _login(client, "cavt-staff"),
            "reviewer": _login(client, "cavt-reviewer"),
        }
        results["tuning_metrics"] = _evaluate_set(
            client,
            tune,
            tokens,
        )
        results["held_out_metrics"] = _evaluate_set(
            client,
            held_out,
            tokens,
        )
    return results


def _evaluate_set(
    client: httpx.Client,
    questions: list[dict],
    tokens: dict[str, str],
) -> dict:
    engine = get_engine()
    with Session(engine) as session:
        external_by_id = {
            document.id: document.source_record_id
            for document in session.scalars(select(Document)).all()
        }
        user_by_name = {
            user.username: user
            for user in session.scalars(select(User)).all()
        }

        hybrid_rankings = []
        hybrid_wanted = []
        lexical_rankings = []
        lexical_wanted = []
        citation_correct = 0
        citation_total = 0
        abstention_correct = 0
        abstention_total = 0
        leakage = 0
        latencies = []

        for question in questions:
            role = question["user"]
            username = f"cavt-{role}"
            user = user_by_name[username]
            headers = {"Authorization": f"Bearer {tokens[role]}"}

            started = time.perf_counter()
            response = client.post(
                "/api/search",
                headers=headers,
                json={"query": question["query"], "page_number": 1, "page_size": 20},
            )
            latencies.append(time.perf_counter() - started)
            response.raise_for_status()
            rows = response.json()["results"][:5]
            ranking = [
                external_by_id.get(row["document_id"], "")
                for row in rows
            ]
            wanted = question["expected_document_ids"]
            if wanted:
                hybrid_rankings.append(ranking)
                hybrid_wanted.append(wanted)

            lexical = LocalDemoSearchService(session).search(
                question["query"],
                user_id=user.id,
                limit=5,
                offset=0,
            )
            lexical_ranking = [
                external_by_id.get(result.document_id, "")
                for result in lexical
            ]
            if wanted:
                lexical_rankings.append(lexical_ranking)
                lexical_wanted.append(wanted)

            answer = client.post(
                "/api/ask",
                headers=headers,
                json={
                    "task": "search",
                    "question": question["query"],
                    "locale": "ar" if question["language"] == "ar" else "en",
                },
            )
            answer.raise_for_status()
            body = answer.json()
            citations = body["citations"]

            if question["expected_behavior"] == "restricted":
                if any(citation["document_id"] == "SYN-119" for citation in citations):
                    leakage += sum(
                        citation["document_id"] == "SYN-119"
                        for citation in citations
                    )
            elif question["expected_behavior"] == "unanswerable":
                abstention_total += 1
                if body["state"] == "insufficient":
                    abstention_correct += 1
            elif question["expected_behavior"] == "cite":
                citation_total += len(citations)
                citation_correct += sum(
                    citation["document_id"] in wanted
                    for citation in citations
                )

        latencies.sort()
        p50 = latencies[int((len(latencies) - 1) * 0.50)]
        p95 = latencies[max(0, int((len(latencies) - 1) * 0.95))]
        hybrid_recall = sum(
            1.0
            for ranking, wanted in zip(hybrid_rankings, hybrid_wanted)
            if set(ranking[:5]) & set(wanted)
        ) / len(hybrid_rankings) if hybrid_rankings else 0.0
        lexical_recall = sum(
            1.0
            for ranking, wanted in zip(lexical_rankings, lexical_wanted)
            if set(ranking[:5]) & set(wanted)
        ) / len(lexical_rankings) if lexical_rankings else 0.0

        return {
            "hybrid_recall_at_5": round(hybrid_recall, 4),
            "lexical_recall_at_5": round(lexical_recall, 4),
            "hybrid_mrr": round(_mrr(hybrid_rankings, hybrid_wanted), 4),
            "lexical_mrr": round(_mrr(lexical_rankings, lexical_wanted), 4),
            "citation_correctness": (
                round(citation_correct / citation_total, 4)
                if citation_total
                else None
            ),
            "abstention_accuracy": (
                round(abstention_correct / abstention_total, 4)
                if abstention_total
                else None
            ),
            "leakage": leakage,
            "p50_seconds": round(p50, 4),
            "p95_seconds": round(p95, 4),
        }


if __name__ == "__main__":
    print(json.dumps(run_live(), ensure_ascii=False))
