import logging
import re
from collections import OrderedDict
from threading import Lock

import httpx

from app.ai.answer_gemini import GeminiAnswerGenerationAdapter, GEMINI_API_BASE
from app.config import settings


logger = logging.getLogger(__name__)
ID_PATTERN = re.compile(
    r"\b[A-Z][A-Z0-9]{0,15}-\d{1,8}(?:-[A-Z0-9]+)*\b",
    re.IGNORECASE,
)
DATE_PATTERN = re.compile(
    r"(?<!\w)(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|"
    r"\d{1,2}[-/]\d{1,2}[-/]\d{2,4})(?!\w)"
)
NUMBER_PATTERN = re.compile(
    r"(?<![\w])(?:\d+(?:[.,]\d+)*|[٠-٩]+)(?![\w])",
    re.UNICODE,
)
LATIN_NAME_PATTERN = re.compile(
    r"\b[A-Z][A-Za-z'’-]*(?:\s+[A-Z][A-Za-z'’-]*)+\b"
)
ARABIC_ENTITY_PATTERN = re.compile(
    r"(?:مؤسسة|شركة|جامعة|السيد|السيدة|الدكتور|الأستاذ)\s+"
    r"([\u0600-\u06ff]+(?:\s+[\u0600-\u06ff]+){0,2})"
)
LANGUAGE_NAMES = {"ar": "Arabic", "en": "English"}
MAX_CACHE_ENTRIES = 512


class GeminiQueryTranslationRateLimited(RuntimeError):
    """Raised so callers can stop rather than send more Gemini requests."""


class GeminiQueryTranslationAdapter:
    _cache: OrderedDict[tuple[str, str, str, str], str | None] = OrderedDict()
    _cache_lock = Lock()

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        requests_per_minute: int = 10,
        timeout_seconds: float = 3.0,
    ) -> None:
        if not api_key.strip() or not model.strip():
            raise ValueError("Gemini translation requires configured credentials.")
        if not 1 <= requests_per_minute <= 10:
            raise ValueError("Gemini request pacing must be between 1 and 10 RPM.")
        if timeout_seconds <= 0 or timeout_seconds > 3.0:
            raise ValueError("Translation timeout must be between 0 and 3 seconds.")
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._pacer = GeminiAnswerGenerationAdapter(
            api_key=api_key,
            model=model,
            requests_per_minute=requests_per_minute,
            timeout_seconds=timeout_seconds,
        )

    def translate(
        self,
        question: str,
        *,
        source_language: str,
        target_language: str,
    ) -> str | None:
        if (
            source_language not in LANGUAGE_NAMES
            or target_language not in LANGUAGE_NAMES
        ):
            raise ValueError("Unsupported translation language.")
        if source_language == target_language:
            return None
        normalized_question = question.strip()
        if not normalized_question:
            return None
        cache_key = (
            self._model,
            source_language,
            target_language,
            normalized_question,
        )
        with self._cache_lock:
            if cache_key in self._cache:
                self._cache.move_to_end(cache_key)
                return self._cache[cache_key]

        if not self._pacer.try_pace_request():
            logger.info(
                "Skipping query translation because the Gemini request budget is busy."
            )
            return None
        masked_question, placeholders = self._mask_protected_terms(
            normalized_question
        )
        try:
            with httpx.Client(timeout=self._timeout_seconds) as client:
                response = client.post(
                    f"{GEMINI_API_BASE}/models/{self._model}:generateContent",
                    headers={
                        "x-goog-api-key": self._api_key,
                        "Content-Type": "application/json",
                    },
                    json={
                        "contents": [{
                            "role": "user",
                            "parts": [{
                                "text": self._translation_prompt(
                                    masked_question,
                                    source_language,
                                    target_language,
                                )
                            }],
                        }],
                        "generationConfig": {
                            "temperature": 0,
                            "maxOutputTokens": 512,
                        },
                    },
                )
        except httpx.TimeoutException:
            logger.warning(
                "Gemini query translation timed out; using the original query."
            )
            self._remember(cache_key, None)
            return None
        except httpx.HTTPError:
            logger.warning("Gemini query translation failed; using the original query.")
            self._remember(cache_key, None)
            return None

        if response.status_code == 429:
            retry_after = GeminiAnswerGenerationAdapter._retry_after_seconds(
                response
            )
            self._pacer.pause_after_rate_limit(retry_after)
            self._remember(cache_key, None)
            raise GeminiQueryTranslationRateLimited(
                "Gemini rate limited query translation."
            )
        if response.status_code >= 400:
            logger.warning(
                "Gemini query translation returned HTTP %s; using the original query.",
                response.status_code,
            )
            self._remember(cache_key, None)
            return None

        translation = self._response_text(response)
        restored = self._restore_protected_terms(translation, placeholders)
        if restored is None:
            logger.warning(
                "Gemini query translation did not preserve protected terms; "
                "using the original query."
            )
            self._remember(cache_key, None)
            return None
        self._remember(cache_key, restored)
        return restored

    @staticmethod
    def _translation_prompt(
        question: str,
        source_language: str,
        target_language: str,
    ) -> str:
        return (
            f"Translate only this {LANGUAGE_NAMES[source_language]} question "
            f"into {LANGUAGE_NAMES[target_language]}. Preserve every supplied "
            "placeholder exactly. Do not answer, summarize, explain, add facts, "
            "or translate anything inside a placeholder. Output only the translated "
            f"question.\n\n{question}"
        )

    @classmethod
    def _mask_protected_terms(
        cls,
        question: str,
    ) -> tuple[str, list[tuple[str, str]]]:
        candidates: list[tuple[int, int, str]] = []
        for pattern in (
            ID_PATTERN,
            DATE_PATTERN,
            NUMBER_PATTERN,
            LATIN_NAME_PATTERN,
        ):
            candidates.extend(
                (match.start(), match.end(), match.group(0))
                for match in pattern.finditer(question)
            )
        candidates.extend(
            (match.start(1), match.end(1), match.group(1))
            for match in ARABIC_ENTITY_PATTERN.finditer(question)
        )
        candidates.sort(key=lambda item: (-(item[1] - item[0]), item[0]))
        selected: list[tuple[int, int, str]] = []
        for start, end, term in candidates:
            if any(
                start < other_end and end > other_start
                for other_start, other_end, _other_term in selected
            ):
                continue
            selected.append((start, end, term))
        selected.sort()
        placeholders = [
            (f"CAVTTERM{index:03d}END", term)
            for index, (_start, _end, term) in enumerate(selected)
        ]
        masked = question
        for (start, end, _term), (placeholder, _original) in reversed(
            list(zip(selected, placeholders, strict=True))
        ):
            masked = masked[:start] + placeholder + masked[end:]
        return masked, placeholders

    @staticmethod
    def _restore_protected_terms(
        translation: str | None,
        placeholders: list[tuple[str, str]],
    ) -> str | None:
        if (
            not translation
            or len(translation) > 2000
            or "\n" in translation
        ):
            return None
        restored = translation.strip()
        for placeholder, original in placeholders:
            if restored.count(placeholder) != 1:
                return None
            restored = restored.replace(placeholder, original)
        return restored or None

    @staticmethod
    def _response_text(response: httpx.Response) -> str | None:
        try:
            payload = response.json()
            text = "".join(
                part.get("text", "")
                for candidate in payload["candidates"]
                for part in candidate["content"]["parts"]
                if isinstance(part, dict)
            ).strip()
            return text
        except (KeyError, TypeError, ValueError):
            return None

    @classmethod
    def _remember(
        cls,
        key: tuple[str, str, str, str],
        value: str | None,
    ) -> None:
        with cls._cache_lock:
            cls._cache[key] = value
            cls._cache.move_to_end(key)
            while len(cls._cache) > MAX_CACHE_ENTRIES:
                cls._cache.popitem(last=False)


def create_query_translation_adapter() -> GeminiQueryTranslationAdapter | None:
    if (
        not settings.cross_language_search_enabled
        or not settings.effective_gemini_enabled
        or settings.demo_mode
        or settings.gemini_api_key is None
        or not settings.gemini_api_key.get_secret_value().strip()
    ):
        return None
    return GeminiQueryTranslationAdapter(
        api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.gemini_model,
        requests_per_minute=settings.gemini_requests_per_minute,
    )
