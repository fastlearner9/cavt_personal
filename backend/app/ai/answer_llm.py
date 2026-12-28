import json
from typing import Any

import httpx

from app.ai.answer import (
    AnswerGenerationError,
    AnswerGenerationResult,
)
from app.ai.answer_gemini import GeminiAnswerGenerationAdapter


class _GroundedLlmAdapter:
    provider = "llm"

    def __init__(self, *, model: str, timeout_seconds: float = 35.0) -> None:
        self._model = model
        self._timeout_seconds = timeout_seconds

    def compose(
        self,
        task: str,
        question: str,
        locale: str,
        evidence,
    ) -> AnswerGenerationResult:
        if not evidence:
            return AnswerGenerationResult(
                answer="", state="insufficient", claims=[], warnings=[]
            )
        prompt = GeminiAnswerGenerationAdapter._answer_prompt(
            task, question, locale, evidence
        )
        system = GeminiAnswerGenerationAdapter._system_instruction()
        payload = self._generate(prompt, system)
        try:
            claims = [
                {"text": claim["text"], "chunk_ids": claim["evidence_ids"]}
                for claim in payload["claims"]
            ]
            allowed = {item.chunk_id for item in evidence}
            if any(
                evidence_id not in allowed
                for claim in claims
                for evidence_id in claim["chunk_ids"]
            ):
                raise ValueError("LLM referenced unavailable evidence.")
            return AnswerGenerationResult.model_validate(
                {
                    "answer": payload["answer"],
                    "state": payload["status"],
                    "claims": claims,
                    "warnings": [],
                    "answer_adapter": self.provider,
                    "answer_model": self._model,
                }
            )
        except Exception as exc:
            raise AnswerGenerationError(
                f"{self.provider} returned output outside the answer contract."
            ) from exc

    def _generate(self, prompt: str, system: str) -> dict[str, Any]:
        raise NotImplementedError

    def suggest(self, report, guide_rules):
        return None

    @staticmethod
    def _parse_json(content: str) -> dict[str, Any]:
        content = content.strip()
        if content.startswith("```"):
            content = content.split("\n", 1)[1].rsplit("```", 1)[0].strip()
        start = content.find("{")
        end = content.rfind("}")
        if start < 0 or end < start:
            raise AnswerGenerationError("LLM returned no JSON object.")
        return json.loads(content[start : end + 1])


class OllamaAnswerAdapter(_GroundedLlmAdapter):
    provider = "ollama"

    def __init__(
        self,
        *,
        model: str,
        api_base: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 35.0,
    ) -> None:
        super().__init__(model=model, timeout_seconds=timeout_seconds)
        self._api_base = api_base.rstrip("/")

    def _generate(self, prompt: str, system: str) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=self._timeout_seconds) as client:
                response = client.post(
                    f"{self._api_base}/api/chat",
                    json={
                        "model": self._model,
                        "messages": [
                            {"role": "system", "content": system},
                            {"role": "user", "content": prompt},
                        ],
                        "stream": False,
                        "format": "json",
                        "options": {"temperature": 0},
                    },
                )
        except httpx.TimeoutException as exc:
            raise AnswerGenerationError("Ollama timed out.") from exc
        except httpx.HTTPError as exc:
            raise AnswerGenerationError("Ollama request failed.") from exc
        if response.status_code >= 400:
            raise AnswerGenerationError(
                f"Ollama request failed with HTTP {response.status_code}."
            )
        try:
            content = response.json()["message"]["content"]
            return self._parse_json(content)
        except (KeyError, json.JSONDecodeError) as exc:
            raise AnswerGenerationError("Ollama returned invalid JSON.") from exc


class OpenAiCompatibleAnswerAdapter(_GroundedLlmAdapter):
    provider = "openai_compatible"

    def __init__(
        self,
        *,
        api_base: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 35.0,
    ) -> None:
        super().__init__(model=model, timeout_seconds=timeout_seconds)
        self._api_base = api_base.rstrip("/")
        self._api_key = api_key

    def _generate(self, prompt: str, system: str) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._api_key}"}
        try:
            with httpx.Client(timeout=self._timeout_seconds) as client:
                response = client.post(
                    f"{self._api_base}/chat/completions",
                    headers=headers,
                    json={
                        "model": self._model,
                        "messages": [
                            {"role": "system", "content": system},
                            {"role": "user", "content": prompt},
                        ],
                        "temperature": 0,
                        "response_format": {"type": "json_object"},
                    },
                )
        except httpx.TimeoutException as exc:
            raise AnswerGenerationError("OpenAI-compatible request timed out.") from exc
        except httpx.HTTPError as exc:
            raise AnswerGenerationError(
                "OpenAI-compatible request failed."
            ) from exc
        if response.status_code >= 400:
            raise AnswerGenerationError(
                "OpenAI-compatible request failed with HTTP "
                f"{response.status_code}."
            )
        try:
            content = response.json()["choices"][0]["message"]["content"]
            return self._parse_json(content)
        except (KeyError, IndexError, json.JSONDecodeError) as exc:
            raise AnswerGenerationError(
                "OpenAI-compatible provider returned invalid JSON."
            ) from exc
