import re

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
        guide_text = guide_rules[0].quote
        folder_match = re.search(r"\bbelong in\s+(\S+)", guide_text, re.IGNORECASE)
        category_match = re.search(
            r"\bcategory\s+([^,.;]+)",
            guide_text,
            re.IGNORECASE,
        )
        department_match = re.search(
            r"\bdepartment\s+([^,.;]+)",
            guide_text,
            re.IGNORECASE,
        )
        tag_match = re.search(r"\btag\s+([A-Za-z0-9_-]+)", guide_text, re.IGNORECASE)
        return FilingSuggestion(
            category=(
                category_match.group(1).strip()
                if category_match
                else report.kind or "report"
            ),
            department=(
                department_match.group(1).strip()
                if department_match
                else report.department
            ),
            owner=None,
            folder=folder_match.group(1).rstrip(".,;") if folder_match else "/Review",
            tags=[tag_match.group(1)] if tag_match else ["report"],
            guide_evidence_id=guide_rules[0].chunk_id,
        )
