from app.phase3_live_evaluate import _finish_metrics, _new_metrics


def test_answerability_threshold_scan_counts_false_answers_and_refusals() -> None:
    state = _new_metrics()
    state["answerability_scores"] = [
        {"behavior": "cite", "score": 0.6},
        {"behavior": "unanswerable", "score": 0.4},
        {"behavior": "restricted", "score": 0.3},
    ]

    metrics = _finish_metrics(state)
    thresholds = {
        row["threshold"]: row
        for row in metrics["answerability_thresholds"]
    }

    assert thresholds[0.5]["false_answers"] == 0
    assert thresholds[0.5]["false_refusals"] == 0
    assert thresholds[0.2]["false_answers"] == 2
    assert thresholds[0.7]["false_refusals"] == 1
