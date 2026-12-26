import pytest
from pydantic import SecretStr

from app.config import settings
from app.run_eval import _validate_database


def test_official_tune_guard_allows_extractive_mode(monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "embedding_mode", "e5")
    monkeypatch.setattr(settings, "gemini_enabled", False)
    monkeypatch.setattr(settings, "answer_mode", "extractive")
    monkeypatch.setattr(settings, "database_url", None)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        _validate_database(allow_tune_split=True)


def test_official_tune_guard_allows_gemini_when_configured(monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "embedding_mode", "e5")
    monkeypatch.setattr(settings, "gemini_enabled", True)
    monkeypatch.setattr(settings, "answer_mode", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("synthetic-test-key"))
    monkeypatch.setattr(settings, "database_url", None)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        _validate_database(allow_tune_split=True)


def test_holdout_and_non_tune_evaluation_stays_extractive_only(monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    monkeypatch.setattr(settings, "embedding_mode", "e5")
    monkeypatch.setattr(settings, "gemini_enabled", True)
    monkeypatch.setattr(settings, "answer_mode", "gemini")
    with pytest.raises(RuntimeError, match="Gemini disabled"):
        _validate_database()
