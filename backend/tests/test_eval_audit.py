from app.eval_audit import audit


def test_legacy_manifest_audit_reports_known_fixture_mismatches() -> None:
    result = audit()

    assert result["questions"] == 60
    assert result["held_out"] == 15
    assert not result["passed"]
    assert result["checks"]["permission_mismatches"]["count"] == 4
    assert result["checks"]["category_expectation_mismatches"]["count"] == 45
    assert result["checks"]["query_language_mismatches"]["count"] == 23
    assert result["checks"]["unbacked_scanned_cases"]["count"] > 0
