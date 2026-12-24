import json
from pathlib import Path

from app.synthetic_corpus import generate
from app.evaluate import build_questions


def audit() -> dict:
    records = generate()
    by_id = {record["external_id"]: record for record in records}
    questions = build_questions()
    errors = []
    for question in questions:
        if len([q for q in questions if q["held_out"]]) != 15:
            errors.append("held-out count is not 15")
            break
        for expected_id in question["expected_document_ids"]:
            if expected_id not in by_id:
                errors.append(f"{question['id']}: missing expected ID {expected_id}")
            if question["expected_behavior"] == "restricted":
                if question["user"] == "staff":
                    errors.append(f"{question['id']}: staff cannot receive restricted expectation")
    required_behaviors = {
        "cite",
        "restricted",
        "unanswerable",
        "conflict",
        "cite-low-ocr",
    }
    present = {question["expected_behavior"] for question in questions}
    missing_behaviors = required_behaviors - present
    if missing_behaviors:
        errors.append(f"missing behaviors: {sorted(missing_behaviors)}")
    return {
        "questions": len(questions),
        "held_out": sum(question["held_out"] for question in questions),
        "tuning": sum(not question["held_out"] for question in questions),
        "errors": errors,
        "passed": not errors,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False))
