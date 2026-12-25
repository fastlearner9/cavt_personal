import json
import re
from pathlib import Path
from typing import Any

from app.synthetic_corpus import generate


REQUIRED_PHASE3_BEHAVIORS = {
    "cite",
    "conflict",
    "restricted",
    "superseded",
    "unanswerable",
}
ROLE_BY_USER = {
    "staff": "staff",
    "staff-two": "staff",
    "reviewer": "reviewer",
}


def load_questions(path: Path) -> list[dict[str, Any]]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise RuntimeError(f"Cannot read evaluation manifest: {path}") from exc
    questions = []
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            question = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Invalid JSON in {path} at line {line_number}."
            ) from exc
        if not isinstance(question, dict):
            raise ValueError(
                f"Evaluation entry at line {line_number} must be an object."
            )
        questions.append(question)
    return questions


def audit_phase3_questions(
    questions: list[dict[str, Any]],
    *,
    expected_count: int = 30,
) -> dict[str, Any]:
    records = {record["external_id"]: record for record in generate()}
    errors: list[str] = []
    ids = [question.get("id") for question in questions]
    if len(questions) != expected_count:
        errors.append(
            f"expected {expected_count} questions, found {len(questions)}"
        )
    if len(set(ids)) != len(ids):
        errors.append("question IDs are not unique")

    for question in questions:
        question_id = question.get("id", "<missing-id>")
        username = question.get("user")
        language = question.get("language")
        query = question.get("query", "")
        behavior = question.get("expected_behavior")
        expected_ids = question.get("expected_document_ids", [])
        target_ids = question.get("target_document_ids", [])
        if not isinstance(expected_ids, list) or not isinstance(target_ids, list):
            errors.append(f"{question_id}: expected/target IDs must be lists")
            continue
        if language not in {"ar", "en"}:
            errors.append(f"{question_id}: unsupported language {language!r}")
        has_arabic = bool(re.search(r"[\u0600-\u06ff]", query))
        if (language == "ar") is not has_arabic:
            errors.append(f"{question_id}: query language does not match its label")
        if username not in ROLE_BY_USER:
            errors.append(f"{question_id}: unknown synthetic user {username!r}")
            continue
        if behavior not in REQUIRED_PHASE3_BEHAVIORS:
            errors.append(f"{question_id}: unsupported behavior {behavior!r}")

        evidence_ids = [*expected_ids, *target_ids]
        evidence_languages: set[str] = set()
        for document_id in evidence_ids:
            record = records.get(document_id)
            if record is None:
                errors.append(f"{question_id}: unknown document ID {document_id}")
                continue
            evidence_languages.add(record["language"])
            acl = record["acl"]
            username_acl = f"cavt-{username}" in acl["users"]
            role_acl = ROLE_BY_USER[username] in acl["roles"]
            accessible = username_acl or role_acl
            if document_id in expected_ids and not accessible:
                errors.append(
                    f"{question_id}: user {username} cannot read expected "
                    f"document {document_id}"
                )
            if (
                behavior == "restricted"
                and document_id in target_ids
                and accessible
            ):
                errors.append(
                    f"{question_id}: restricted target {document_id} is "
                    f"readable by {username}"
                )

        if evidence_languages:
            cross_language = any(
                evidence_language != language
                for evidence_language in evidence_languages
            )
            if bool(question.get("cross_language")) != cross_language:
                errors.append(
                    f"{question_id}: cross-language flag disagrees with evidence"
                )
        if behavior in {"unanswerable", "restricted"} and expected_ids:
            errors.append(
                f"{question_id}: {behavior} question has expected documents"
            )
        if behavior == "conflict" and len(expected_ids) < 2:
            errors.append(f"{question_id}: conflict needs at least two sources")
        if behavior == "superseded" and not expected_ids:
            errors.append(f"{question_id}: superseded question has no evidence")

    present_behaviors = {question.get("expected_behavior") for question in questions}
    missing_behaviors = REQUIRED_PHASE3_BEHAVIORS - present_behaviors
    if missing_behaviors:
        errors.append(f"missing behaviors: {sorted(missing_behaviors)}")

    counts = {
        language: sum(question.get("language") == language for question in questions)
        for language in ("ar", "en")
    }
    return {
        "questions": len(questions),
        "language_counts": counts,
        "behaviors": sorted(present_behaviors),
        "errors": errors,
        "passed": not errors,
    }


def audit_judging_questions(
    questions: list[dict[str, Any]],
    *,
    expected_count: int = 100,
) -> dict[str, Any]:
    records = {record["external_id"]: record for record in generate()}
    errors: list[str] = []
    ids = [question.get("id") for question in questions]
    if len(questions) != expected_count:
        errors.append(
            f"expected {expected_count} questions, found {len(questions)}"
        )
    if len(set(ids)) != len(ids):
        errors.append("question IDs are not unique")

    for question in questions:
        question_id = question.get("id", "<missing-id>")
        username = question.get("user")
        language = question.get("language")
        query = question.get("query", "")
        behavior = question.get("expected_behavior")
        expected_ids = question.get("expected_document_ids", [])
        target_ids = question.get("target_document_ids", [])
        held_out = question.get("held_out")
        if not isinstance(expected_ids, list) or not isinstance(target_ids, list):
            errors.append(f"{question_id}: expected/target IDs must be lists")
            continue
        if language not in {"ar", "en"}:
            errors.append(f"{question_id}: unsupported language {language!r}")
        has_arabic = bool(re.search(r"[\u0600-\u06ff]", query))
        if (language == "ar") is not has_arabic:
            errors.append(f"{question_id}: query language does not match its label")
        if username not in ROLE_BY_USER:
            errors.append(f"{question_id}: unknown synthetic user {username!r}")
            continue
        if behavior not in REQUIRED_PHASE3_BEHAVIORS:
            errors.append(f"{question_id}: unsupported behavior {behavior!r}")
        if not isinstance(held_out, bool):
            errors.append(f"{question_id}: held_out must be boolean")

        evidence_languages: set[str] = set()
        for document_id in [*expected_ids, *target_ids]:
            record = records.get(document_id)
            if record is None:
                errors.append(f"{question_id}: unknown document ID {document_id}")
                continue
            evidence_languages.add(record["language"])
            acl = record["acl"]
            accessible = (
                f"cavt-{username}" in acl["users"]
                or ROLE_BY_USER[username] in acl["roles"]
            )
            if document_id in expected_ids and not accessible:
                errors.append(
                    f"{question_id}: user {username} cannot read expected "
                    f"document {document_id}"
                )
            if behavior == "restricted" and document_id in target_ids and accessible:
                errors.append(
                    f"{question_id}: restricted target {document_id} is "
                    f"readable by {username}"
                )

        if evidence_languages:
            cross_language = any(
                evidence_language != language
                for evidence_language in evidence_languages
            )
            if bool(question.get("cross_language")) != cross_language:
                errors.append(
                    f"{question_id}: cross-language flag disagrees with evidence"
                )
        if behavior in {"unanswerable", "restricted"} and expected_ids:
            errors.append(
                f"{question_id}: {behavior} question has expected documents"
            )
        if behavior == "restricted" and not target_ids:
            errors.append(f"{question_id}: restricted question has no target")
        if behavior == "unanswerable" and target_ids:
            errors.append(f"{question_id}: unanswerable question has a target")
        if behavior == "conflict" and len(expected_ids) < 2:
            errors.append(f"{question_id}: conflict needs at least two sources")
        if behavior == "superseded" and not expected_ids:
            errors.append(f"{question_id}: superseded question has no evidence")
        if behavior == "superseded":
            if any(records.get(document_id, {}).get("status") != "superseded"
                   for document_id in expected_ids):
                errors.append(
                    f"{question_id}: expected evidence is not superseded"
                )

    held_out_count = sum(question.get("held_out") is True for question in questions)
    if held_out_count != 30:
        errors.append(f"expected 30 check questions, found {held_out_count}")
    unanswerable_or_restricted = sum(
        question.get("expected_behavior") in {"unanswerable", "restricted"}
        for question in questions
    )
    if unanswerable_or_restricted < expected_count // 2:
        errors.append("fewer than half the questions are unanswerable/restricted")

    present_behaviors = {
        question.get("expected_behavior") for question in questions
    }
    missing_behaviors = REQUIRED_PHASE3_BEHAVIORS - present_behaviors
    if missing_behaviors:
        errors.append(f"missing behaviors: {sorted(missing_behaviors)}")

    counts = {
        language: sum(question.get("language") == language for question in questions)
        for language in ("ar", "en")
    }
    return {
        "questions": len(questions),
        "tuning_questions": len(questions) - held_out_count,
        "check_questions": held_out_count,
        "unanswerable_or_restricted": unanswerable_or_restricted,
        "language_counts": counts,
        "behaviors": sorted(present_behaviors),
        "errors": errors,
        "passed": not errors,
    }
