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
from app.text_normalization import (
    arabic_search_aliases,
    is_filing_metadata_question,
    normalize_arabic,
)


RERANKER_STATUS_TIE_MARGIN = 0.01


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

    @staticmethod
    def _entity_keys(text: str) -> set[str]:
        arabic_to_latin = {
            "ب": "b", "ت": "t", "ث": "s", "ج": "j", "ح": "h",
            "خ": "x", "د": "d", "ذ": "z", "ر": "r", "ز": "z",
            "س": "s", "ش": "s", "ص": "s", "ض": "d", "ط": "t",
            "ظ": "z", "ع": "a", "غ": "g", "ف": "f", "ق": "q",
            "ك": "k", "ل": "l", "م": "m", "ن": "n", "ه": "h",
            "ء": "", "ا": "", "و": "", "ي": "", "ى": "",
        }
        normalized = normalize_arabic(text).casefold()
        keys = set()
        for token in re.findall(r"[a-z]+|[\u0600-\u06ff]+", normalized):
            if re.search(r"[\u0600-\u06ff]", token):
                key = "".join(arabic_to_latin.get(character, "") for character in token)
            else:
                key = re.sub(r"[aeiou]", "", token)
            if len(key) >= 3:
                keys.add(key)
        return keys

    def _ranked_evidence(
        self,
        question: str,
        evidence: list[AnswerEvidence],
    ) -> list[AnswerEvidence]:
        normalized_question = normalize_arabic(question).casefold()
        ranking_question = " ".join(
            (question, *arabic_search_aliases(question))
        )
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
        filing_markers = (
            "file", "filing", "folder", "classification guide", "archive",
            "إيداع", "أرشف", "مجلد", "التصنيف",
        )
        if is_filing_metadata_question(question) or any(
            marker in normalized_question for marker in filing_markers
        ):
            guides = [
                item for item in evidence
                if item.metadata is not None
                and getattr(item.metadata, "kind", None) == "guide"
            ]
            if guides:
                guide_ids = {item.chunk_id for item in guides}
                return guides + [item for item in evidence if item.chunk_id not in guide_ids]
        if evidence and all(item.reranker_score is not None for item in evidence):
            ranked = sorted(
                evidence,
                key=lambda item: item.reranker_score or 0.0,
                reverse=True,
            )
            if asks_for_superseded and not self._is_conflict_question(question):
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
            top_score = ranked[0].reranker_score or 0.0
            near_tied = [
                item
                for item in ranked
                if top_score - (item.reranker_score or 0.0)
                <= RERANKER_STATUS_TIE_MARGIN
            ]
            status_priority = {
                "active": 0,
                "approved": 0,
                "draft": 1,
                "pending": 1,
                "superseded": 2,
            }
            preferred = min(
                near_tied,
                key=lambda item: (
                    status_priority.get(item.status or "", 3),
                    -(item.reranker_score or 0.0),
                ),
            )
            if preferred.chunk_id != ranked[0].chunk_id:
                preferred_id = preferred.chunk_id
                return [preferred] + [
                    item for item in ranked if item.chunk_id != preferred_id
                ]
            return ranked

        question_tokens = self._tokens(ranking_question)
        e5_ranked = self._score_with_e5(ranking_question, evidence)
        if e5_ranked is not None:
            if asks_for_superseded and not self._is_conflict_question(question):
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

    @classmethod
    def _is_version_comparison(cls, question: str) -> bool:
        normalized = normalize_arabic(question).casefold()
        comparison_markers = (
            "compare", "comparison", "contrast", "قارن", "مقارنة", "مقارنه",
        )
        version_markers = (
            "version", "versions", "procedure", "procedures", "إصدار", "نسخة", "إجراء",
        )
        return (
            any(marker in normalized for marker in comparison_markers)
            and any(marker in normalized for marker in version_markers)
        )

    @staticmethod
    def _requested_version_number(question: str) -> str | None:
        normalized = normalize_arabic(question).casefold()
        ordinals = {
            "first": "1",
            "second": "2",
            "third": "3",
            "fourth": "4",
            "fifth": "5",
            "الاول": "1",
            "الاولى": "1",
            "الثاني": "2",
            "الثانيه": "2",
            "الثالث": "3",
            "الثالثه": "3",
            "الرابع": "4",
            "الرابعه": "4",
            "الخامس": "5",
            "الخامسه": "5",
        }
        numeral = r"(\d{1,3})(?:st|nd|rd|th)?"
        version_nouns = r"(?:version|edition|(?:ال)?نسخه|(?:ال)?اصدار)"
        for pattern in (
            rf"\b{version_nouns}\s+(?:number\s+)?{numeral}\b",
            rf"\b{numeral}\s+{version_nouns}\b",
            rf"\b(first|second|third|fourth|fifth)\s+{version_nouns}\b",
            rf"(?:{version_nouns})\s+(الاول|الاولى|الثاني|الثانيه|"
            rf"الثالث|الثالثه|الرابع|الرابعه|الخامس|الخامسه)\b",
        ):
            match = re.search(pattern, normalized)
            if match:
                value = next(group for group in match.groups() if group is not None)
                return ordinals.get(value, str(int(value)) if value.isdigit() else None)
        return None

    @staticmethod
    def _asks_which_version_replaced_an_earlier_one(question: str) -> bool:
        normalized = normalize_arabic(question).casefold()
        return bool(
            re.search(
                r"\b(?:which|what)\s+(?:(?:version|edition|procedure|rule)\s+)?"
                r"(?:replaced|superseded)\b",
                normalized,
            )
            or re.search(
                r"(?:اي|ما)\s+(?:(?:نسخه|اصدار|اجراء|قاعده)\s+)?"
                r"(?:الذي\s+|التي\s+)?(?:استبدل|حلت\s+محل|حل\s+محل)",
                normalized,
            )
        )

    @classmethod
    def _same_topic(
        cls,
        first: AnswerEvidence,
        second: AnswerEvidence,
    ) -> bool:
        excluded = {
            "synthetic", "contradiction", "approved", "draft",
            "superseded", "replaced", "still", "was",
        }
        first_tokens = cls._tokens(first.quote) - excluded
        second_tokens = cls._tokens(second.quote) - excluded
        return len(first_tokens & second_tokens) >= 2

    @staticmethod
    def _version_pair(evidence: list[AnswerEvidence]) -> tuple[AnswerEvidence, AnswerEvidence] | None:
        by_record_id = {
            item.metadata.id: item for item in evidence
            if item.metadata is not None
            and not isinstance(item.metadata, dict)
            and item.metadata.id
        }
        for current in evidence:
            previous_id = (
                current.metadata.supersedes
                if current.metadata is not None and not isinstance(current.metadata, dict)
                else None
            )
            previous = by_record_id.get(previous_id or "")
            if previous is not None and current.status in {"approved", "active"}:
                return current, previous
        return None

    @staticmethod
    def _partner_history(
        question: str,
        evidence: list[AnswerEvidence],
    ) -> list[AnswerEvidence]:
        normalized_question = unicodedata.normalize("NFC", question).casefold()
        partners = {
            item.metadata.partner
            for item in evidence
            if item.metadata is not None
            and item.metadata.partner
            and item.metadata.partner.casefold() in normalized_question
        }
        if not partners:
            question_keys = MockAnswerGenerationAdapter._entity_keys(question)
            partners = {
                item.metadata.partner for item in evidence
                if item.metadata is not None and item.metadata.partner
                and question_keys & MockAnswerGenerationAdapter._entity_keys(item.metadata.partner)
            }
        if len(partners) != 1:
            return []
        partner = next(iter(partners))
        related = [
            item
            for item in evidence
            if item.metadata is not None
            and item.metadata.partner == partner
        ]
        return sorted(
            related,
            key=lambda item: (
                item.date or date.min,
                item.chunk_id,
            ),
        )[:3]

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
                answer_adapter="extractive",
            )

        if task == "agreements":
            history = self._partner_history(question, evidence)
            if len(history) > 1:
                return AnswerGenerationResult(
                    answer=" ".join(item.quote for item in history),
                    state="answered",
                    claims=[
                        AnswerClaim(
                            text=item.quote,
                            chunk_ids=[item.chunk_id],
                        )
                        for item in history
                    ],
                    warnings=[],
                    answer_adapter="extractive",
                )

        ranked = self._ranked_evidence(question, evidence)
        if self._is_version_comparison(question):
            pair = self._version_pair(evidence)
            if pair is not None:
                return AnswerGenerationResult(
                    answer=" ".join(item.quote for item in pair),
                    state="answered",
                    claims=[AnswerClaim(text=item.quote, chunk_ids=[item.chunk_id]) for item in pair],
                    warnings=[], answer_adapter="extractive",
                )
        requested_version = self._requested_version_number(question)
        if requested_version is not None:
            requested_items = [
                item
                for item in ranked
                if item.metadata is not None
                and item.metadata.version == requested_version
            ]
            if not requested_items:
                return AnswerGenerationResult(
                    answer="",
                    state="insufficient",
                    claims=[],
                    warnings=[],
                    answer_adapter="extractive",
                )
            requested_chunk_ids = {item.chunk_id for item in requested_items}
            ranked = requested_items + [
                item for item in ranked if item.chunk_id not in requested_chunk_ids
            ]
        elif self._asks_which_version_replaced_an_earlier_one(question):
            pair = self._version_pair(evidence)
            current_items = (
                [pair[0]]
                if pair is not None
                else [
                    item
                    for item in ranked
                    if item.status in {"approved", "active"}
                ]
            )
            if current_items:
                current_chunk_ids = {item.chunk_id for item in current_items}
                ranked = current_items + [
                    item
                    for item in ranked
                    if item.chunk_id not in current_chunk_ids
                ]
        pair = self._version_pair(evidence)
        normalized_question = normalize_arabic(question).casefold()
        if pair and any(marker in normalized_question for marker in (
            "current", "latest", "currently", "most recent", "حالي", "الحالي", "الأحدث", "احدث",
        )):
            ranked = [pair[0], *[item for item in ranked if item.chunk_id != pair[0].chunk_id]]
        selected_items = [ranked[0]]
        if self._is_conflict_question(question):
            drafts = [
                item
                for item in ranked
                if item.status in {"draft", "pending"}
                or "draft" in item.quote.casefold()
                or "مسودة" in item.quote
            ]
            superseded_items = [
                item
                for item in ranked
                if item.status == "superseded"
                or "superseded" in item.quote.casefold()
                or "استبدل" in item.quote
            ]
            matching_pairs = [
                (draft, superseded)
                for draft in drafts
                for superseded in superseded_items
                if draft.chunk_id != superseded.chunk_id
                and self._same_topic(draft, superseded)
            ]
            if matching_pairs:
                selected_items = list(matching_pairs[0])
            else:
                return AnswerGenerationResult(
                    answer="",
                    state="insufficient",
                    claims=[],
                    warnings=[],
                    answer_adapter="extractive",
                )

        answer = " ".join(item.quote for item in selected_items)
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
        conflict = len(selected_items) > 1
        return AnswerGenerationResult(
            answer=answer,
            state="conflict" if conflict else "answered",
            claims=[
                AnswerClaim(
                    text=item.quote,
                    chunk_ids=[item.chunk_id],
                )
                for item in selected_items
            ],
            warnings=warnings,
            answer_adapter="extractive",
        )

    def suggest(
        self,
        report: FilingReport,
        guide_rules: list[AnswerEvidence],
    ) -> FilingSuggestion | None:
        if not guide_rules:
            return None
        guide_text = guide_rules[0].quote
        folder_match = re.search(
            r"\b(?:belong in|folder)\s+(\S+)",
            guide_text,
            re.IGNORECASE,
        )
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
        owner_match = re.search(
            r"\bowner\s+([^,.;]+)",
            guide_text,
            re.IGNORECASE,
        )
        tag_match = re.search(
            r"\btags?\s+([A-Za-z0-9_-]+(?:\s*,\s*[A-Za-z0-9_-]+)*)",
            guide_text,
            re.IGNORECASE,
        )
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
            owner=owner_match.group(1).strip() if owner_match else None,
            folder=folder_match.group(1).rstrip(".,;") if folder_match else "/Review",
            tags=(
                [tag.strip() for tag in tag_match.group(1).split(",")]
                if tag_match
                else ["report"]
            ),
            guide_evidence_id=guide_rules[0].chunk_id,
        )
