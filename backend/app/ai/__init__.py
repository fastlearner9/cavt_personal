"""AI pipeline integration adapters."""

from app.ai.answer import (
    AnswerGenerationError,
    AnswerGenerationAdapter,
    AnswerGenerationResult,
    FilingReport,
    FilingSuggestion,
)
from app.ai.answer_mock import MockAnswerGenerationAdapter
from app.ai.answer_gemini import GeminiAnswerGenerationAdapter
from app.ai.answer_fallback import FallbackAnswerGenerationAdapter
from app.ai.ingestion import AIIngestionAdapter, AIIngestionError
from app.ai.mock import MockAIIngestionAdapter

__all__ = [
    "AIIngestionAdapter",
    "AIIngestionError",
    "AnswerGenerationAdapter",
    "AnswerGenerationError",
    "AnswerGenerationResult",
    "FilingReport",
    "FilingSuggestion",
    "MockAIIngestionAdapter",
    "MockAnswerGenerationAdapter",
    "GeminiAnswerGenerationAdapter",
    "FallbackAnswerGenerationAdapter",
]
