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
