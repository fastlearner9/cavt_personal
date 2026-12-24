import json
import time
from pathlib import Path

from app.synthetic_corpus import generate


EVAL_PATH = Path(__file__).resolve().parents[1] / "eval" / "questions.jsonl"


def build_questions() -> list[dict]:
    corpus = generate()
    approved_procurement = [
        record for record in corpus
        if record["external_id"] == "SYN-001"
    ]
    partner = [
        record for record in corpus
        if record["partner"] == "Partner Alpha"
        and record["doc_type"] in {"correspondence", "agreement"}
    ]
    filing = [
        record for record in corpus
        if record["doc_type"] == "training_report"
    ]
    followup = [
        record for record in corpus
        if record["external_id"] == "SYN-012"
    ]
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
        if category == "latest":
            expected = approved_procurement[0]["external_id"] if approved_procurement else "SYN-001"
        elif category == "partner":
            expected = partner[0]["external_id"] if partner else "SYN-002"
        elif category == "filing":
            expected = filing[0]["external_id"] if filing else "SYN-003"
        else:
            expected = followup[0]["external_id"] if followup else "SYN-012"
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
        if behavior == "restricted":
            query_text = "SYN-119 restricted synthetic record"
        elif behavior == "unanswerable":
            query_text = "COMET-UNANSWERABLE no such synthetic record"
        elif language == "ar" and category == "latest":
            query_text = "ما أحدث إجراء اعتماد مشتريات؟"
        else:
            query_text = question
        questions.append({
            "id": f"SYN-EVAL-{i + 1:03d}",
            "category": category,
            "user": "staff" if restricted else "staff",
            "language": "ar" if cross_language else language,
            "query": query_text,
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
