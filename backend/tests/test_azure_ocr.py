from types import SimpleNamespace

import pytest

from app.ai.azure_ocr import AzureDocumentIntelligenceOCR
from app.ai.ingestion import AIIngestionError


class FakeAzureClient:
    def __init__(self):
        self.calls = []

    def begin_analyze_document(self, model_id, *, body, content_type):
        self.calls.append((model_id, body, content_type))
        return SimpleNamespace(
            result=lambda: SimpleNamespace(
                pages=[SimpleNamespace(words=[
                    SimpleNamespace(content="synthetic", confidence=0.9),
                    SimpleNamespace(content="page", confidence=0.8),
                ])],
                content="synthetic page",
            )
        )


def test_azure_ocr_uses_prebuilt_read_and_caches_by_hash_and_page():
    client = FakeAzureClient()
    provider = AzureDocumentIntelligenceOCR("https://example.invalid", "test-key", client=client)
    first = provider.read_pdf_page("hash-1", 2, b"synthetic pdf")
    second = provider.read_pdf_page("hash-1", 2, b"synthetic pdf")
    assert first[0] == "synthetic page"
    assert first[1] == pytest.approx(0.85)
    assert second == first
    assert client.calls == [("prebuilt-read", b"synthetic pdf", "application/pdf")]


def test_azure_ocr_rejects_pages_above_free_tier_file_limit():
    provider = AzureDocumentIntelligenceOCR(
        "https://example.invalid", "test-key", client=FakeAzureClient()
    )
    with pytest.raises(AIIngestionError, match="4 MB"):
        provider.read_pdf_page("hash-1", 1, b"x" * (4 * 1024 * 1024 + 1))


def test_azure_ocr_retries_429_after_service_retry_after():
    class RateLimitedClient(FakeAzureClient):
        def __init__(self):
            super().__init__()
            self.failed = False

        def begin_analyze_document(self, model_id, *, body, content_type):
            if not self.failed:
                self.failed = True
                error = RuntimeError("throttled")
                error.status_code = 429
                error.response = SimpleNamespace(headers={"Retry-After": "3"})
                raise error
            return super().begin_analyze_document(model_id, body=body, content_type=content_type)

    delays = []
    provider = AzureDocumentIntelligenceOCR(
        "https://example.invalid", "test-key", client=RateLimitedClient(),
        sleep=delays.append,
    )
    text, confidence = provider.read_pdf_page("unique-hash-429", 1, b"synthetic pdf")
    assert text == "synthetic page"
    assert confidence == pytest.approx(0.85)
    assert 3.0 in delays
