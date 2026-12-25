from pathlib import Path

from app.eval_manifest import (
    audit_judging_questions,
    audit_phase3_questions,
    load_questions,
)


MANIFEST = Path(__file__).resolve().parents[1] / "eval" / "questions_phase3.jsonl"
JUDGING_MANIFEST = (
    Path(__file__).resolve().parents[1]
    / "eval"
    / "questions_judging_v1.jsonl"
)


def test_phase3_manifest_has_valid_ids_languages_and_permissions() -> None:
    questions = load_questions(MANIFEST)
    result = audit_phase3_questions(questions)

    assert result["passed"], result["errors"]
    assert result["questions"] == 30
    assert result["language_counts"] == {"ar": 15, "en": 15}


def test_phase3_audit_rejects_an_expected_document_the_user_cannot_read() -> None:
    questions = load_questions(MANIFEST)
    question = next(item for item in questions if item["id"] == "CAVT-P3-001")
    question["expected_document_ids"] = ["SYN-119"]

    result = audit_phase3_questions(questions)

    assert not result["passed"]
    assert any("cannot read expected document SYN-119" in error for error in result["errors"])


def test_judging_manifest_has_70_tuning_and_30_check_questions() -> None:
    questions = load_questions(JUDGING_MANIFEST)

    result = audit_judging_questions(questions)

    assert result["passed"], result["errors"]
    assert result["questions"] == 100
    assert result["tuning_questions"] == 70
    assert result["check_questions"] == 30
    assert result["unanswerable_or_restricted"] == 50
    assert result["language_counts"] == {"ar": 50, "en": 50}


def test_judging_audit_rejects_restricted_record_as_expected_evidence() -> None:
    questions = load_questions(JUDGING_MANIFEST)
    question = next(
        item
        for item in questions
        if item["expected_behavior"] == "restricted"
    )
    question["expected_document_ids"] = question["target_document_ids"]

    result = audit_judging_questions(questions)

    assert not result["passed"]
    assert any("cannot read expected document" in error for error in result["errors"])
