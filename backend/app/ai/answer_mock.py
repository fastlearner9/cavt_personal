import re
import unicodedata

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

    @staticmethod
    def _tokens(text: str) -> set[str]:
        normalized = unicodedata.normalize("NFC", text.casefold())
        return {
            token
            for token in re.findall(r"[^\W_]+", normalized, flags=re.UNICODE)
            if len(token) >= 3
        }

    @classmethod
    def _ranked_evidence(
        cls,
        question: str,
        evidence: list[AnswerEvidence],
    ) -> list[AnswerEvidence]:
        question_tokens = cls._tokens(question)
        stopwords = {
            "about", "which", "what", "when", "where", "that", "with",
            "should", "would", "could", "does", "did", "the", "and",
            "for", "from", "this", "was", "are", "reported", "record",
            "synthetic", "document", "says",
            "ما", "أي", "كيف", "ماذا", "هذا", "هذه", "إلى", "على",
            "من", "كان", "تقول", "يذكر", "يجب",
        }
        question_terms = question_tokens - stopwords or question_tokens

        def relevance(item: AnswerEvidence) -> tuple[int, int]:
            metadata_text = ""
            if item.metadata is not None:
                metadata_text = " ".join(
                    value
                    for value in (
                        item.metadata.title,
                        item.metadata.reference,
                        item.metadata.kind,
                    )
                    if value
                )
            item_tokens = cls._tokens(f"{item.quote} {metadata_text}")
            return len(question_terms & item_tokens), len(item.quote)

        return sorted(evidence, key=relevance, reverse=True)

    @classmethod
    def _is_conflict_question(cls, question: str) -> bool:
        normalized = unicodedata.normalize("NFC", question.casefold())
        markers = (
            "compare", "comparison", "contrast", "contradict",
            "conflict", "قارن", "مقارنة", "التناقض", "المتعارض",
        )
        return any(marker in normalized for marker in markers)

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

        ranked = self._ranked_evidence(question, evidence)
        selected_items = [ranked[0]]
        if self._is_conflict_question(question):
            for item in ranked[1:]:
                if item.chunk_id == selected_items[0].chunk_id:
                    continue
                if item.status != selected_items[0].status:
                    selected_items.append(item)
                    break
            if len(selected_items) == 1:
                selected_items.extend(ranked[1:2])

        answer = (
            " | ".join(item.quote for item in selected_items)
            if len(selected_items) > 1
            else selected_items[0].quote
        )
        weak_chunk_ids = [
            item.chunk_id
            for item in selected_items
            if item.weak_ocr
        ]
        warnings = (
            [
                AnswerGenerationWarning(
                    code="weak_ocr",
                    chunk_ids=weak_chunk_ids,
                    message="Verify this quotation against the original scan.",
                )
            ]
            if weak_chunk_ids
            else []
        )
        chunk_ids = [item.chunk_id for item in selected_items]
        return AnswerGenerationResult(
            answer=answer,
            state="answered",
            claims=[
                AnswerClaim(
                    text=answer,
                    chunk_ids=chunk_ids,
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
