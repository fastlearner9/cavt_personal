from app import doctor


def test_gemini_checks_hide_key_values_and_respect_import_policy() -> None:
    enabled = {
        "ANSWER_MODE": "gemini",
        "GEMINI_ENABLED": "true",
        "GEMINI_API_KEY": "never-print-this-test-value",
        "CAVT_DATASET": "synthetic",
        "GEMINI_REQUESTS_PER_MINUTE": "10",
    }

    config_check, quota_check = doctor._gemini_checks(enabled)

    assert config_check.passed
    assert quota_check.passed
    assert "never-print-this-test-value" not in config_check.detail
    assert "never-print-this-test-value" not in config_check.fix

    imported = {
        **enabled,
        "CAVT_DATASET": "imported",
        "IMPORTED_DATA_EXTERNAL_PROCESSING_APPROVED": "false",
        "ANSWER_MODE": "extractive",
    }
    config_check, _quota_check = doctor._gemini_checks(imported)

    assert config_check.passed
    assert "blocked for imported data" in config_check.detail


def test_doctor_checks_remain_read_only_and_emit_actionable_results(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        doctor,
        "_root_environment",
        lambda: {
            "CAVT_DATASET": "synthetic",
            "ANSWER_MODE": "extractive",
            "GEMINI_ENABLED": "false",
            "GEMINI_API_KEY": "",
            "GEMINI_REQUESTS_PER_MINUTE": "10",
        },
    )
    monkeypatch.setattr(doctor, "_compose_ps", lambda: (False, []))
    monkeypatch.setattr(doctor, "_cache_has_files", lambda: False)
    monkeypatch.setattr(
        doctor,
        "_port_check",
        lambda: doctor.Check("port", True, "ok", ""),
    )
    monkeypatch.setattr(
        doctor,
        "_manifest_check",
        lambda _values: doctor.Check("manifest", True, "ok", ""),
    )
    monkeypatch.setattr(
        doctor,
        "_visibility_check",
        lambda _values: doctor.Check("visibility", True, "ok", ""),
    )
    monkeypatch.setattr(
        doctor,
        "_imported_database_check",
        lambda _values: doctor.Check("db", True, "ok", ""),
    )
    monkeypatch.setattr(
        doctor,
        "_ocr_check",
        lambda: doctor.Check("ocr", True, "ok", ""),
    )

    checks = doctor.run_checks()

    assert [check.name for check in checks] == [
        "Docker access",
        "App / reranker",
        "port",
        "Extractive-only configuration",
        "Gemini quota / 429",
        "visibility",
        "db",
        "ocr",
        "manifest",
    ]
    assert not checks[0].passed
    assert "sudo env HOME=/home/yocto docker compose up --build -d" in checks[0].fix
    assert not checks[3].passed
