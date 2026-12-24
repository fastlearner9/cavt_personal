from datetime import date

import httpx

from app.ai.answer_gemini import GeminiAnswerGenerationAdapter
from app.ai.answer import AnswerEvidence, FilingReport
from app.ai.answer_fallback import FallbackAnswerGenerationAdapter
from app.ai.answer import AnswerGenerationError


def _evidence(chunk_id: int, quote: str) -> AnswerEvidence:
    return AnswerEvidence(
        chunk_id=chunk_id,
        document_id="SYNTHETIC-1",
        page=1,
        quote=quote,
        weak_ocr=False,
        date=date(2026, 1, 1),
        status="approved",
        metadata={"source": "shared", "reference": "SYNTHETIC-1"},
    )


def test_gemini_answer_requires_valid_contract(monkeypatch) -> None:
    adapter = GeminiAnswerGenerationAdapter(
        api_key="test-key",
        model="gemini-test",
    )

    def fake_post(*args, **kwargs):
        request = httpx.Request("POST", "https://generativelanguage.googleapis.com")
        return httpx.Response(
            200,
            request=request,
            json={
                "candidates": [{
                    "content": {
                        "parts": [{
                            "text": (
                                '{"answer":"Approved.","state":"answered",'
                                '"claims":[{"text":"Approved.","chunk_ids":[7]}],'
                                '"warnings":[]}'
                            )
                        }]
                    }
                }]
            },
        )

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    result = adapter.compose(
        "search",
        "What was approved?",
        "en",
        [_evidence(7, "Approved.")],
    )
    assert result.answer == "Approved."
    assert result.claims[0].chunk_ids == [7]


def test_gemini_filing_suggests_from_guide(monkeypatch) -> None:
    adapter = GeminiAnswerGenerationAdapter(
        api_key="test-key",
        model="gemini-test",
    )

    def fake_post(*args, **kwargs):
        request = httpx.Request("POST", "https://generativelanguage.googleapis.com")
        return httpx.Response(
            200,
            request=request,
            json={
                "candidates": [{
                    "content": {
                        "parts": [{
                            "text": (
                                '{"category":"Training","department":"Programs",'
                                '"owner":"Records lead","folder":"/Demo/Training",'
                                '"tags":["training"],"guide_evidence_id":42}'
                            )
                        }]
                    }
                }]
            },
        )

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    report = FilingReport(
        document_id="SYNTHETIC-1",
        title="Synthetic report",
        kind="report",
        evidence=[],
    )
    result = adapter.suggest(
        report,
        [_evidence(42, "Training reports belong in /Demo/Training.")],
    )
    assert result is not None
    assert result.folder == "/Demo/Training"
    assert result.guide_evidence_id == 42


def test_answer_adapter_falls_back_to_extractive_on_provider_error() -> None:
    class FailingProvider:
        def compose(self, *args, **kwargs):
            raise AnswerGenerationError("provider unavailable")

        def suggest(self, *args, **kwargs):
            raise AnswerGenerationError("provider unavailable")

    adapter = FallbackAnswerGenerationAdapter(FailingProvider())
    evidence = _evidence(7, "Approved extractive quotation.")

    answer = adapter.compose("search", "What was approved?", "en", [evidence])

    assert answer.answer == "Approved extractive quotation."
    assert answer.claims[0].chunk_ids == [7]
