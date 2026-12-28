import httpx

from app.ai.answer import AnswerGenerationError
from app.ai.answer_llm import OllamaAnswerAdapter, OpenAiCompatibleAnswerAdapter


def test_ollama_adapter_parses_grounded_contract() -> None:
    adapter = OllamaAnswerAdapter(model="test")
    assert adapter._parse_json(
        '{"status":"answered","answer":"4","claims":[{"text":"4","evidence_ids":[123]}]}'
    )["answer"] == "4"


def test_openai_compatible_adapter_parses_fenced_json() -> None:
    adapter = OpenAiCompatibleAnswerAdapter(
        api_base="http://localhost/v1",
        api_key="test",
        model="test",
    )
    parsed = adapter._parse_json(
        '```json\n{"status":"insufficient","answer":"","claims":[]}\n```'
    )
    assert parsed["status"] == "insufficient"


def test_ollama_down_falls_back_to_extractive(monkeypatch) -> None:
    adapter = OllamaAnswerAdapter(
        model="test",
        api_base="http://127.0.0.1:1",
        timeout_seconds=0.1,
    )

    def unavailable(*args, **kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx.Client, "post", unavailable)
    try:
        adapter._generate("{}", "system")
    except AnswerGenerationError:
        pass
    else:
        raise AssertionError("Expected Ollama failure")
