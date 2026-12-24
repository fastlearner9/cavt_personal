import json
import re
import sys
from collections import Counter
from typing import Any

from app.evaluate import EVAL_PATH
from app.synthetic_corpus import generate


ROLE_BY_USER = {
    "staff": "staff",
    "reviewer": "reviewer",
}


def _permitted(record: dict[str, Any], username: str) -> bool:
    role = ROLE_BY_USER.get(username)
    acl = record["acl"]
    return (
        f"cavt-{username}" in acl["users"]
        or (role is not None and role in acl["roles"])
    )


def audit() -> dict[str, Any]:
    records = {record["external_id"]: record for record in generate()}
    questions = [
        json.loads(line)
        for line in EVAL_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    by_issue: dict[str, list[str]] = {
        "missing_expected_ids": [],
        "permission_mismatches": [],
        "category_expectation_mismatches": [],
        "query_language_mismatches": [],
        "cross_language_mismatches": [],
        "unbacked_scanned_cases": [],
    }

    for question in questions:
        question_id = question["id"]
        expected_ids = question["expected_document_ids"]
        for document_id in expected_ids:
            record = records.get(document_id)
            if record is None:
                by_issue["missing_expected_ids"].append(question_id)
                continue
            if not _permitted(record, question["user"]):
                by_issue["permission_mismatches"].append(question_id)

            if question["expected_behavior"] not in {
                "restricted",
                "unanswerable",
                "conflict",
                "cite-low-ocr",
            }:
                category = question["category"]
                if category == "latest":
                    matches_category = document_id == "SYN-001"
                elif category == "partner":
                    matches_category = (
                        record["partner"] == "Partner Alpha"
                        and record["doc_type"] in {"agreement", "correspondence"}
                    )
                elif category == "filing":
                    matches_category = record["doc_type"] == "training_report"
                elif category == "followup":
                    matches_category = record["reply_required"] is True
                else:
                    matches_category = True
                if not matches_category:
                    by_issue["category_expectation_mismatches"].append(question_id)

        query_has_arabic = bool(
            re.search(r"[\u0600-\u06ff]", question["query"])
        )
        if (question["language"] == "ar") is not query_has_arabic:
            by_issue["query_language_mismatches"].append(question_id)

        if expected_ids:
            evidence_languages = {
                records[document_id]["language"]
                for document_id in expected_ids
                if document_id in records
            }
            expected_cross_language = any(
                language != question["language"]
                for language in evidence_languages
            )
            if bool(question["cross_language"]) != expected_cross_language:
                by_issue["cross_language_mismatches"].append(question_id)

        if question["expected_behavior"] == "cite-low-ocr":
            by_issue["unbacked_scanned_cases"].append(question_id)

    held_out = sum(bool(question["held_out"]) for question in questions)
    required_behaviors = {
        "cite",
        "restricted",
        "unanswerable",
        "conflict",
        "cite-low-ocr",
    }
    present_behaviors = {
        question["expected_behavior"] for question in questions
    }
    behavior_counts = dict(
        Counter(question["expected_behavior"] for question in questions)
    )
    language_counts = dict(
        Counter(question["language"] for question in questions)
    )
    cross_language_count = sum(
        bool(question["cross_language"]) for question in questions
    )
    summary = {
        issue: {"count": len(ids), "question_ids": sorted(set(ids))}
        for issue, ids in by_issue.items()
    }
    summary["missing_behaviors"] = sorted(required_behaviors - present_behaviors)
    passed = (
        len(questions) == 60
        and held_out == 15
        and not required_behaviors - present_behaviors
        and {"ar", "en"} <= set(language_counts)
        and cross_language_count > 0
        and all(not item["count"] for item in summary.values() if isinstance(item, dict))
    )
    return {
        "questions": len(questions),
        "held_out": held_out,
        "tuning": len(questions) - held_out,
        "behavior_counts": behavior_counts,
        "language_counts": language_counts,
        "cross_language_questions": cross_language_count,
        "checks": summary,
        "passed": passed,
    }


if __name__ == "__main__":
    result = audit()
    print(json.dumps(result, ensure_ascii=False))
    if not result["passed"]:
        sys.exit(1)
