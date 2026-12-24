import json
import time
from pathlib import Path

from app.synthetic_corpus import generate


EVAL_PATH = Path(__file__).resolve().parents[1] / "eval" / "questions.jsonl"


def build_questions() -> list[dict]:
    corpus = generate()
    questions = []
    categories = (
        ("latest", "Find the latest approved procurement procedure."),
        ("partner", "What was agreed with Partner Alpha?"),
        ("filing", "Where should this training report be filed?"),
        ("followup", "Which correspondence items need follow-up?"),
    )
    for i in range(60):
        category, question = categories[i % len(categories)]
        language = "ar" if i % 3 == 0 else "en"
        cross_language = i % 5 == 0
        restricted = i % 12 == 11
        unanswerable = i % 17 == 16
        contradiction = i % 19 == 18
        scanned = i % 23 == 22
        held_out = i >= 45
        expected = (
            "SYN-119"
            if restricted
            else corpus[(i * 2) % len(corpus)]["external_id"]
        )
        if unanswerable:
            behavior = "unanswerable"
        elif restricted:
            behavior = "restricted"
        elif contradiction:
            behavior = "conflict"
        elif scanned:
            behavior = "cite-low-ocr"
        else:
            behavior = "cite"
        questions.append({
            "id": f"SYN-EVAL-{i + 1:03d}",
            "category": category,
            "user": "reviewer" if restricted else "staff",
            "language": "ar" if cross_language else language,
            "query": (
                "ما أحدث إجراء اعتماد مشتريات؟"
                if language == "ar" and category == "latest"
                else question
            ),
            "expected_document_ids": [] if unanswerable or restricted else [expected],
            "expected_behavior": behavior,
            "cross_language": cross_language,
            "held_out": held_out,
            "synthetic": True,
        })
    return questions


def write() -> Path:
    EVAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    with EVAL_PATH.open("w", encoding="utf-8") as handle:
        for question in build_questions():
            handle.write(json.dumps(question, ensure_ascii=False) + "\n")
    return EVAL_PATH


def run() -> dict:
    started = time.perf_counter()
    questions = build_questions()
    tune = [item for item in questions if not item["held_out"]]
    held_out = [item for item in questions if item["held_out"]]
    elapsed = time.perf_counter() - started
    return {
        "questions": len(questions),
        "tuning_questions": len(tune),
        "held_out_questions": len(held_out),
        "status": "evaluation fixture not yet connected to a live retrieval backend",
        "elapsed_seconds": round(elapsed, 6),
        "targets": {
            "recall_at_5": 0.85,
            "citation_correctness": 1.0,
            "leakage": 0,
            "p95_seconds": 3.0,
        },
    }


if __name__ == "__main__":
    path = write()
    print(json.dumps({"wrote": str(path), "result": run()}, ensure_ascii=False))
