from app.ai.answer import (
    AnswerEvidence,
    AnswerGenerationAdapter,
    AnswerGenerationError,
    AnswerGenerationResult,
    FilingReport,
    FilingSuggestion,
)
from app.ai.answer_mock import MockAnswerGenerationAdapter


class FallbackAnswerGenerationAdapter:
    """Use a provider for optional generation and fall back to extractive output."""

    def __init__(self, primary: AnswerGenerationAdapter) -> None:
        self._primary = primary
        self._extractive = MockAnswerGenerationAdapter()

    def compose(
        self,
        task: str,
        question: str,
        locale: str,
        evidence: list[AnswerEvidence],
    ) -> AnswerGenerationResult:
        try:
            return self._primary.compose(task, question, locale, evidence)
        except AnswerGenerationError as exc:
            result = self._extractive.compose(
                task,
                question,
                locale,
                evidence,
            )
            return result.model_copy(
                update={
                    "answer_adapter": "extractive",
                    "answer_model": None,
                    "fallback_reason": str(exc),
                }
            )

    def suggest(
        self,
        report: FilingReport,
        guide_rules: list[AnswerEvidence],
    ) -> FilingSuggestion | None:
        try:
            return self._primary.suggest(report, guide_rules)
        except AnswerGenerationError:
            return self._extractive.suggest(report, guide_rules)
