import json
from pathlib import Path

import pytest

from app.holdout_evaluate import _percentile, load_holdout_questions


HOLDOUT = Path(__file__).resolve().parents[1] / "eval" / "holdout_v2.jsonl"


def test_holdout_loader_preserves_rows_without_rewriting_expectations() -> None:
    original_rows = [
        json.loads(line)
        for line in HOLDOUT.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    assert load_holdout_questions(HOLDOUT) == original_rows


def test_holdout_loader_rejects_missing_fields(tmp_path: Path) -> None:
    path = tmp_path / "holdout.jsonl"
    path.write_text(
        json.dumps(
            {
                "id": "Q-1",
                "user": "cavt-staff",
                "language": "en",
                "question": "Synthetic question",
                "expected_behavior": "answer",
                "expected_ids": [],
                "forbidden_ids": [],
            }
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="missing required fields"):
        load_holdout_questions(path)


def test_holdout_p50_uses_median_for_even_sample_count() -> None:
    assert _percentile([3.0, 1.0, 2.0, 4.0], 0.50) == 2.5
