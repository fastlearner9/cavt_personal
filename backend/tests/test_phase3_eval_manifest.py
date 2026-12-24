from pathlib import Path

from app.eval_manifest import audit_phase3_questions, load_questions


MANIFEST = Path(__file__).resolve().parents[1] / "eval" / "questions_phase3.jsonl"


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
