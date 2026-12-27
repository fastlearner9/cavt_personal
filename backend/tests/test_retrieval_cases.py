import csv
import json
import re
from collections import Counter

from app.config import BACKEND_DIR
from app.retrieval_cases import build_retrieval_cases
from app.retrieval_evaluate import RetrievalMetrics, _peak_memory_mib


ARABIC_PATTERN = re.compile(r"[\u0600-\u06ff]")


def test_synthetic_retrieval_cases_have_balanced_nonoverlapping_splits() -> None:
    tuning, confirmation = build_retrieval_cases()

    assert len(tuning) == 40
    assert len(confirmation) == 20
    assert not (
        {case["id"] for case in tuning}
        & {case["id"] for case in confirmation}
    )
    assert Counter(case["direction"] for case in tuning) == {
        "ar_to_ar": 10,
        "en_to_en": 10,
        "ar_to_en": 10,
        "en_to_ar": 10,
    }
    assert Counter(case["direction"] for case in confirmation) == {
        "ar_to_ar": 5,
        "en_to_en": 5,
        "ar_to_en": 5,
        "en_to_ar": 5,
    }
    assert all(
        (case["language"] == "ar") is bool(ARABIC_PATTERN.search(case["query"]))
        for case in [*tuning, *confirmation]
    )
    assert {
        case["expected_behavior"] for case in [*tuning, *confirmation]
    } >= {"cite", "unanswerable", "restricted"}


def test_retrieval_metrics_include_recall_mrr_leaks_and_failure_stage() -> None:
    metrics = RetrievalMetrics()
    metrics.add(
        question_id="low-ranked",
        ranking=[f"SYN-{index:03d}" for index in range(2, 11)]
        + ["SYN-001"],
        expected={"SYN-001"},
        elapsed_ms=12,
        leaked_hits=0,
        leak_checks=10,
    )
    metrics.add(
        question_id="missing",
        ranking=["SYN-002", "SYN-003"],
        expected={"SYN-004"},
        elapsed_ms=18,
        leaked_hits=0,
        leak_checks=2,
    )

    summary = metrics.summary()

    assert summary["recall_at_1"] == 0
    assert summary["recall_at_5"] == 0
    assert summary["mrr"] == 0.05
    assert summary["leaked_hits"] == 0
    assert summary["latency_ms"]["p95"] == 18
    assert summary["failure_stages"] == {
        "low-ranked": "ranked_too_low",
        "missing": "not_retrieved",
    }


def test_case_writer_creates_distinct_reviewable_files(tmp_path) -> None:
    tuning, confirmation = build_retrieval_cases()
    tuning_path = tmp_path / "retrieval_v2_tuning.jsonl"
    confirmation_path = tmp_path / "retrieval_v2_confirmation.jsonl"
    tuning_path.write_text(
        "".join(json.dumps(case, ensure_ascii=False) + "\n" for case in tuning),
        encoding="utf-8",
    )
    confirmation_path.write_text(
        "".join(
            json.dumps(case, ensure_ascii=False) + "\n"
            for case in confirmation
        ),
        encoding="utf-8",
    )

    assert len(tuning_path.read_text(encoding="utf-8").splitlines()) == 40
    assert len(confirmation_path.read_text(encoding="utf-8").splitlines()) == 20


def test_official_question_template_is_empty_and_has_only_headers() -> None:
    with open(
        BACKEND_DIR / "eval" / "official_question_template.csv",
        newline="",
        encoding="utf-8",
    ) as handle:
        rows = list(csv.reader(handle))

    assert len(rows) == 1
    assert rows[0] == [
        "id",
        "direction",
        "language",
        "question",
        "user",
        "expected_file_ids",
        "expected_behavior",
        "notes",
    ]


def test_peak_memory_reports_a_positive_value() -> None:
    assert _peak_memory_mib() > 0
