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
from app.text_normalization import arabic_search_aliases, normalize_arabic


class MockAnswerGenerationAdapter:
    """Return deterministic extractive output; no real AI generation is performed."""

    def __init__(self) -> None:
        self._e5_adapter = None

    def _candidate_sentences(self, evidence: AnswerEvidence) -> list[str]:
        sentences = [
            part.strip()
            for part in re.findall(
                r".*?(?:[.!?؟。]|$)",
                evidence.quote,
                flags=re.DOTALL,
            )
            if part.strip()
        ]
        return sentences or [evidence.quote.strip()]

    def _score_with_e5(
        self,
        question: str,
        evidence: list[AnswerEvidence],
    ) -> list[AnswerEvidence] | None:
        try:
            if self._e5_adapter is None:
                from app.ai.search_e5 import MultilingualE5QueryEmbeddingAdapter

                self._e5_adapter = MultilingualE5QueryEmbeddingAdapter()
            query_embedding = self._e5_adapter.embed_query(question)
            candidates: list[tuple[float, int, AnswerEvidence]] = []
            passage_texts: list[str] = []
            candidate_refs: list[tuple[int, AnswerEvidence, str]] = []
            for evidence_index, item in enumerate(evidence):
                title = (
                    item.metadata.title
                    if item.metadata is not None and item.metadata.title
                    else ""
                )
                for sentence in self._candidate_sentences(item):
                    passage_text = f"{title} {sentence}".strip()
                    passage_texts.append(passage_text)
                    candidate_refs.append((evidence_index, item, sentence))
            passage_embeddings = self._e5_adapter.embed_passages(passage_texts)
            for passage_index, (evidence_index, item, sentence) in enumerate(
                candidate_refs
            ):
                passage_embedding = passage_embeddings[passage_index]
                dot = sum(
                    left * right
                    for left, right in zip(query_embedding, passage_embedding)
                )
                candidates.append((dot, evidence_index, item.model_copy(
                    update={"quote": sentence}
                )))
            candidates.sort(key=lambda value: (value[0], -value[1]), reverse=True)
            ranked: list[AnswerEvidence] = []
            seen: set[int] = set()
            for _score, evidence_index, item in candidates:
                if evidence_index in seen:
                    continue
                seen.add(evidence_index)
                ranked.append(item)
            return ranked
        except (ImportError, OSError, RuntimeError, ValueError):
            return None

    @staticmethod
    def _tokens(text: str) -> set[str]:
        normalized = unicodedata.normalize("NFC", text.casefold())
        return {
            token
            for token in re.findall(r"[^\W_]+", normalized, flags=re.UNICODE)
            if len(token) >= 3
        }

    def _ranked_evidence(
        self,
        question: str,
        evidence: list[AnswerEvidence],
    ) -> list[AnswerEvidence]:
        normalized_question = normalize_arabic(question).casefold()
        ranking_question = " ".join(
            (question, *arabic_search_aliases(question))
        )
        former_match = re.search(r"former-record-key-(\d+)", question)
        if former_match is not None:
            former_id = f"SYN-{int(former_match.group(1)):03d}-PREV"
            exact = [
                item
                for item in evidence
                if former_id in (
                    f"{item.quote} "
                    f"{item.metadata.reference if item.metadata and item.metadata.reference else ''}"
                    f"{item.metadata.title if item.metadata and item.metadata.title else ''}"
                )
            ]
            if exact:
                exact_ids = {item.chunk_id for item in exact}
                return exact + [
                    item for item in evidence if item.chunk_id not in exact_ids
                ]

        marker_match = re.search(r"vault-[A-Za-z0-9-]+-current", question)
        if marker_match is not None:
            marker = marker_match.group(0).casefold()
            exact = [
                item
                for item in evidence
                if marker in f"{item.quote} {item.metadata.title if item.metadata and item.metadata.title else ''}".casefold()
            ]
            if exact:
                exact_ids = {item.chunk_id for item in exact}
                return exact + [item for item in evidence if item.chunk_id not in exact_ids]

        superseded_markers = (
            "superseded",
            "replaced",
            "archived decision",
            "استبدل",
            "استبدلت",
        )
        asks_for_superseded = any(
            marker in normalized_question
            for marker in superseded_markers
        )
        if evidence and all(item.reranker_score is not None for item in evidence):
            ranked = sorted(
                evidence,
                key=lambda item: item.reranker_score or 0.0,
                reverse=True,
            )
            if asks_for_superseded:
                superseded = [
                    item
                    for item in ranked
                    if item.status == "superseded"
                    or "superseded" in item.quote.casefold()
                    or "replaced" in item.quote.casefold()
                    or "استبدل" in normalize_arabic(item.quote).casefold()
                ]
                if superseded:
                    superseded_ids = {item.chunk_id for item in superseded}
                    return superseded + [
                        item
                        for item in ranked
                        if item.chunk_id not in superseded_ids
                    ]
            return ranked

        question_tokens = self._tokens(ranking_question)
        title_matches: list[AnswerEvidence] = []
        title_ids: set[int] = set()
        stopwords = {
            "which", "what", "when", "where", "that", "with", "should",
            "would", "could", "does", "did", "the", "and", "for", "from",
            "هذا", "هذه", "إلى", "على", "من", "ما", "أي",
        }
        title_terms = question_tokens - stopwords
        for item in evidence:
            title = item.metadata.title if item.metadata and item.metadata.title else ""
            title_tokens = self._tokens(title)
            if len(title_terms & title_tokens) >= 2:
                title_matches.append(item)
                title_ids.add(item.chunk_id)
        if title_matches:
            title_match_ids = title_ids
            return title_matches + [
                item for item in evidence if item.chunk_id not in title_match_ids
            ]

        e5_ranked = self._score_with_e5(ranking_question, evidence)
        if e5_ranked is not None:
            if asks_for_superseded:
                superseded = [
                    item
                    for item in e5_ranked
                    if item.status == "superseded"
                    or "superseded" in item.quote.casefold()
                    or "replaced" in item.quote.casefold()
                    or "استبدل" in normalize_arabic(item.quote).casefold()
                ]
                if superseded:
                    superseded_ids = {
                        item.chunk_id
                        for item in superseded
                    }
                    return superseded + [
                        item
                        for item in e5_ranked
                        if item.chunk_id not in superseded_ids
                    ]
            return e5_ranked

        question_tokens = self._tokens(ranking_question)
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
            item_tokens = self._tokens(f"{item.quote} {metadata_text}")
            return len(question_terms & item_tokens), len(item.quote)

        lexical_ranked = sorted(evidence, key=relevance, reverse=True)
        if asks_for_superseded:
            superseded = [
                item
                for item in lexical_ranked
                if item.status == "superseded"
                or "superseded" in item.quote.casefold()
                or "replaced" in item.quote.casefold()
                or "استبدل" in normalize_arabic(item.quote).casefold()
            ]
            if superseded:
                superseded_ids = {item.chunk_id for item in superseded}
                return superseded + [
                    item
                    for item in lexical_ranked
                    if item.chunk_id not in superseded_ids
                ]
        return lexical_ranked

    @classmethod
    def _is_conflict_question(cls, question: str) -> bool:
        normalized = normalize_arabic(question).casefold()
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
            draft = next(
                (
                    item
                    for item in evidence
                    if item.status in {"draft", "pending"}
                    or "draft" in item.quote.casefold()
                    or "مسودة" in item.quote
                ),
                None,
            )
            superseded = next(
                (
                    item
                    for item in evidence
                    if item.status == "superseded"
                    or "superseded" in item.quote.casefold()
                    or "استبدل" in item.quote
                ),
                None,
            )
            if draft is not None and superseded is not None:
                ranked_by_chunk = {
                    item.chunk_id: item
                    for item in ranked
                }
                selected_items = [
                    ranked_by_chunk.get(draft.chunk_id, draft),
                    ranked_by_chunk.get(superseded.chunk_id, superseded),
                ]
            else:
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
