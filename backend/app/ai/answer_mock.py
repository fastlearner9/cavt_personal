from app.ai.answer import (
    AnswerClaim,
    AnswerEvidence,
    AnswerGenerationResult,
    AnswerGenerationWarning,
    AnswerLocale,
    AnswerTask,
    FilingReport,
    FilingSuggestion,
)


class MockAnswerGenerationAdapter:
    """Return deterministic extractive output; no real AI generation is performed."""

    def compose(
        self,
        task: AnswerTask,
        question: str,
        locale: AnswerLocale,
        evidence: list[AnswerEvidence],
    ) -> AnswerGenerationResult:
        if not evidence:
            return AnswerGenerationResult(
                answer="",
                state="insufficient",
                claims=[],
                warnings=[],
            )

        selected = evidence[0]
        warnings = (
            [
                AnswerGenerationWarning(
                    code="weak_ocr",
                    chunk_ids=[selected.chunk_id],
                    message="Verify this quotation against the original scan.",
                )
            ]
            if selected.weak_ocr
            else []
        )
        return AnswerGenerationResult(
            answer=selected.quote,
            state="answered",
            claims=[
                AnswerClaim(
                    text=selected.quote,
                    chunk_ids=[selected.chunk_id],
                )
            ],
            warnings=warnings,
        )

    def suggest(
        self,
        report: FilingReport,
        guide_rules: list[AnswerEvidence],
    ) -> FilingSuggestion | None:
        if not guide_rules:
            return None
        return FilingSuggestion(
            category=report.kind or "report",
            department=report.department,
            owner=None,
            folder="/Review",
            tags=["report"],
            guide_evidence_id=guide_rules[0].chunk_id,
        )
