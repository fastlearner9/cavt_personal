from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.ai.answer_gemini import GeminiAnswerGenerationAdapter
from app.ai.query_translation import (
    GeminiQueryTranslationAdapter,
    GeminiQueryTranslationRateLimited,
    create_query_translation_adapter,
)
from app.config import settings


class FakeGeminiResponse:
    def __init__(
        self,
        status_code: int,
        text: str = "",
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.headers = headers or {}
        self._text = text

    def json(self) -> dict[str, Any]:
        return {
            "candidates": [{
                "content": {
                    "parts": [{"text": self._text}],
                }
            }]
        }


class FakeGeminiClient:
    def __init__(
        self,
        response_factory: Callable[[], FakeGeminiResponse],
        **_kwargs: Any,
    ) -> None:
        self._response_factory = response_factory
        self.requests: list[dict[str, Any]] = []

    def __enter__(self) -> "FakeGeminiClient":
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def post(self, _url: str, **kwargs: Any) -> FakeGeminiResponse:
        self.requests.append(kwargs)
        return self._response_factory()


@pytest.fixture(autouse=True)
def clear_translation_state() -> None:
    with GeminiQueryTranslationAdapter._cache_lock:
        GeminiQueryTranslationAdapter._cache.clear()
    with GeminiAnswerGenerationAdapter._request_lock:
        GeminiAnswerGenerationAdapter._last_request_at.clear()
    with GeminiAnswerGenerationAdapter._cooldown_lock:
        GeminiAnswerGenerationAdapter._cooldowns.clear()


def test_translation_preserves_protected_terms_and_caches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clients: list[FakeGeminiClient] = []

    def client_factory(**kwargs: Any) -> FakeGeminiClient:
        client = FakeGeminiClient(
            lambda: FakeGeminiResponse(
                200,
                "ما الذي تم الاتفاق عليه مع CAVTTERM000END بخصوص "
                "CAVTTERM001END حتى CAVTTERM002END؟",
            ),
            **kwargs,
        )
        clients.append(client)
        return client

    monkeypatch.setattr("app.ai.query_translation.httpx.Client", client_factory)
    adapter = GeminiQueryTranslationAdapter(
        api_key="test-key",
        model="translation-cache-test",
    )
    question = "What did Noor Foundation agree for SYN-104 by 2027-06-01?"

    translated = adapter.translate(
        question,
        source_language="en",
        target_language="ar",
    )
    cached = adapter.translate(
        question,
        source_language="en",
        target_language="ar",
    )

    assert translated == (
        "ما الذي تم الاتفاق عليه مع Noor Foundation بخصوص "
        "SYN-104 حتى 2027-06-01؟"
    )
    assert cached == translated
    assert len(clients) == 1
    prompt = clients[0].requests[0]["json"]["contents"][0]["parts"][0]["text"]
    assert "Translate only" in prompt
    assert "Do not answer" in prompt
    assert "Noor Foundation" not in prompt
    assert "SYN-104" not in prompt
    assert "2027-06-01" not in prompt


def test_translation_timeout_falls_back_to_original_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class TimeoutClient(FakeGeminiClient):
        def post(self, _url: str, **kwargs: Any) -> FakeGeminiResponse:
            raise httpx.ReadTimeout("translation timeout")

    monkeypatch.setattr(
        "app.ai.query_translation.httpx.Client",
        lambda **kwargs: TimeoutClient(lambda: FakeGeminiResponse(200), **kwargs),
    )
    adapter = GeminiQueryTranslationAdapter(
        api_key="test-key",
        model="translation-timeout-test",
    )

    assert adapter.translate(
        "original question",
        source_language="en",
        target_language="ar",
    ) is None


def test_translation_429_is_propagated_and_cools_down_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.ai.query_translation.httpx.Client",
        lambda **kwargs: FakeGeminiClient(
            lambda: FakeGeminiResponse(
                429,
                headers={"Retry-After": "30"},
            ),
            **kwargs,
        ),
    )
    adapter = GeminiQueryTranslationAdapter(
        api_key="test-key",
        model="translation-429-test",
    )

    with pytest.raises(GeminiQueryTranslationRateLimited):
        adapter.translate(
            "original question",
            source_language="en",
            target_language="ar",
        )

    assert (
        GeminiAnswerGenerationAdapter._cooldowns["translation-429-test"]
        > 0
    )


def test_translation_requires_flag_and_imported_data_approval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "cross_language_search_enabled", True)
    monkeypatch.setattr(settings, "gemini_enabled", True)
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("test-key"))
    monkeypatch.setattr(settings, "gemini_model", "translation-gating-test")
    monkeypatch.setattr(settings, "cavt_dataset", "imported")
    monkeypatch.setattr(
        settings,
        "imported_data_external_processing_approved",
        False,
    )

    assert create_query_translation_adapter() is None

    monkeypatch.setattr(
        settings,
        "imported_data_external_processing_approved",
        True,
    )
    assert isinstance(
        create_query_translation_adapter(),
        GeminiQueryTranslationAdapter,
    )
