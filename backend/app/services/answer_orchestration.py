import re
import unicodedata
import os
from datetime import date, timedelta
from dataclasses import dataclass
from time import perf_counter
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.ai.answer import (
    AnswerClaim,
    AnswerEvidence,
    AnswerGenerationAdapter,
    AnswerGenerationResult,
)
from app.ai.answer_fallback import FallbackAnswerGenerationAdapter
from app.ai.answer_mock import MockAnswerGenerationAdapter
from app.auth import document_access_condition
from app.models import Chunk, Document, DocumentPage
from app.schemas import (
    AnswerState,
    AskCitation,
    AskClarificationOption,
    AskItem,
    AskRequest,
    AskResponse,
    AskWarning,
    DocumentVersionResponse,
)
from app.services.document_search import (
    DocumentSearchResult,
    SearchService,
)
from app.services.answer_evidence import build_answer_evidence
from app.services.answer_context import (
    clear_answer_context,
    get_answer_context,
    set_answer_context,
)
from app.text_normalization import is_filing_metadata_question, normalize_arabic
from app.ai.answer_reranker import (
    RERANKER_CONFLICT_MIN_SCORE,
    RERANKER_MIN_SCORE,
    CrossEncoderAnswerReranker,
)

DOCUMENT_REFERENCE_PATTERN = re.compile(
    r"\b[A-Z][A-Z0-9]{0,15}-\d{1,8}(?:-[A-Z0-9]+)*\b",
    re.IGNORECASE,
)
RECORD_ID_PATTERN = re.compile(
    r"\b[A-Z][A-Z0-9]{1,15}-\d{1,8}(?:-[A-Z0-9]+)*\b",
    re.IGNORECASE,
)
NUMBER_FACT_PATTERN = re.compile(r"(?<!\w)\d+(?:[,.٬٫]\d+)*(?!\w)")
ARABIC_DIGIT_TRANSLATION = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹",
    "01234567890123456789",
)
STATUS_SYNONYMS = {
    "approved": ("approved", "authorized", "accepted", "معتمد", "معتمدة", "موافق عليه", "موافق عليها"),
    "draft": ("draft", "provisional", "مسودة"),
    "pending": ("pending", "awaiting review", "under review", "قيد المراجعة", "بانتظار المراجعة", "معلق", "معلقة"),
    "superseded": ("superseded", "replaced", "obsolete", "استبدل", "مستبدل", "مستبدلة"),
    "rejected": ("rejected", "declined", "مرفوض", "مرفوضة"),
    "closed": ("closed", "resolved", "مغلق", "مغلقة"),
    "open": ("open", "unresolved", "مفتوح", "مفتوحة"),
    "current": ("current", "effective", "ساري", "سارية", "نافذ", "نافذة"),
}
CLAIM_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "does", "for",
    "from", "has", "have", "in", "is", "it", "of", "on", "or", "the",
    "this", "to", "was", "were", "what", "which", "with", "يتم", "في",
    "من", "على", "و", "هو", "هي", "ذلك", "هذه", "هذا", "ما", "أي",
    "عن", "إلى", "أن", "انه", "إنه", "كان", "كانت", "تم", "قد", "لـ",
}
RECORD_NUMBER_PATTERN = re.compile(
    r"\b(?:record|document)\s+(?:(?:number|no\.?)\s*)?(\d{1,8})\b"
    r"|(?:السجل|المستند)\s*(?:رقم\s*)?(\d{1,8})",
    re.IGNORECASE,
)
TRAILING_NUMBER_PATTERN = re.compile(r"(\d+)$")
REFERENCE_NUMBER_PATTERN = re.compile(
    r"\b(?:reference|ref\.?)\s*(?:(?:number|no\.?)\s*)?[:#-]?\s*(\d{1,8})\b"
    r"|(?:الرقم المرجعي|رقم مرجعي)\s*[:#-]?\s*(\d{1,8})",
    re.IGNORECASE,
)
FOLLOW_UP_PATTERN = re.compile(
    r"^(?:and\b|also\b|what about\b|is it\b|does it\b|did it\b|"
    r"was it\b|will it\b|can it\b|could it\b|"
    r"(?:who|when|where|why|how|what|which)\b.*\b"
    r"(?:it|that|this|they|them|these|those)\b|"
    r"و(?:من|متى|أين|اين|ماذا|ما|كيف)\b|هل هو\b|"
    r"(?:من|متى|أين|اين|لماذا|كيف|ماذا|ما)\b.*"
    r"(?:ذلك|هذا|هذه|تلك|هو|هي|هم|هن))",
    re.IGNORECASE,
)


class InvalidAnswerGenerationOutput(RuntimeError):
    """Raised when generated output is malformed or cites unavailable evidence."""


@dataclass(frozen=True)
class HydratedEvidence:
    chunk: Chunk
    document: Document
    evidence: AnswerEvidence


class AnswerOrchestrationService:
    def __init__(
        self,
        session: Session,
        search_service_factory: Callable[[], SearchService],
        answer_adapter: AnswerGenerationAdapter,
        answer_reranker: CrossEncoderAnswerReranker | None = None,
    ) -> None:
        self._session = session
        self._search_service_factory = search_service_factory
        self._answer_adapter = answer_adapter
        self._answer_reranker = answer_reranker

    def ask(self, request: AskRequest, *, user_id: int) -> AskResponse:
        started_at = perf_counter()
        if request.task == "followups" or self._is_followups_question(
            request.question
        ):
            return self._ask_followups(request, user_id=user_id, started_at=started_at)
        if request.task == "filing":
            answer = (
                "خدمة الإيداع غير متاحة بعد."
                if request.locale == "ar"
                else "Filing assistance is not available yet."
            )
            return self._empty_response(
                state="review",
                answer=answer,
                started_at=started_at,
            )

        filing_question = (
            request.task == "search"
            and self._is_filing_question(request.question)
            and not self._is_conflict_question(request.question)
        )
        active_context = get_answer_context(user_id)
        is_follow_up = bool(
            active_context
            and not filing_question
            and FOLLOW_UP_PATTERN.search(request.question.strip())
        )
        effective_question = (
            f"{active_context.pending_question} {request.question}"
            if is_follow_up and active_context
            else request.question
        )

        search_service = self._search_service_factory()
        search_results = search_service.search(
            effective_question,
            user_id=user_id,
            limit=int(os.environ.get("CAVT_SEARCH_LIMIT", "10")),
            offset=0,
        )
        if filing_question:
            guide_results = search_service.search(
                "filing classification guide",
                user_id=user_id,
                limit=5,
                offset=0,
            )
            seen_chunk_ids = {item.chunk_id for item in search_results}
            search_results.extend(
                item
                for item in guide_results
                if item.chunk_id not in seen_chunk_ids
            )
        hydrated = self._hydrate_evidence(user_id, search_results)
        if filing_question:
            existing_chunk_ids = {item.evidence.chunk_id for item in hydrated}
            hydrated.extend(
                item
                for item in self._authorized_filing_guides(user_id)
                if item.evidence.chunk_id not in existing_chunk_ids
            )
        if request.document_id is not None:
            hydrated = [
                item for item in hydrated
                if item.document.id == request.document_id
            ]
        elif is_follow_up and active_context:
            hydrated = [
                item for item in hydrated
                if item.document.id == active_context.document_id
            ]
        if request.task == "agreements" and hydrated:
            hydrated = self._expand_authorized_partner_evidence(
                user_id,
                hydrated,
                effective_question,
            )
        if not hydrated:
            if is_follow_up:
                clear_answer_context(user_id)
            return self._empty_response(
                state="insufficient",
                answer=self._not_found_answer(request.locale),
                started_at=started_at,
            )

        explicit_references = {
            reference.casefold()
            for reference in DOCUMENT_REFERENCE_PATTERN.findall(
                effective_question
            )
        }
        if explicit_references:
            available_references = {
                value.casefold()
                for item in hydrated
                for value in (
                    item.evidence.metadata.id if item.evidence.metadata else None,
                    (
                        item.evidence.metadata.reference
                        if item.evidence.metadata
                        else None
                    ),
                )
                if value
            }
            if not explicit_references.issubset(available_references):
                return self._empty_response(
                    state="insufficient",
                    answer=self._not_found_answer(request.locale),
                    started_at=started_at,
                )

        requested_record_numbers = {
            str(int(match.group(1) or match.group(2)))
            for match in RECORD_NUMBER_PATTERN.finditer(effective_question)
        }
        if requested_record_numbers:
            available_record_numbers = set()
            for item in hydrated:
                metadata = item.evidence.metadata
                if metadata is None or metadata.id is None:
                    metadata_values = ()
                else:
                    metadata_values = (metadata.id, metadata.reference or "")
                for value in metadata_values:
                    match = TRAILING_NUMBER_PATTERN.search(value)
                    if match:
                        available_record_numbers.add(str(int(match.group(1))))
                for match in REFERENCE_NUMBER_PATTERN.finditer(
                    item.evidence.quote
                ):
                    number = match.group(1) or match.group(2)
                    available_record_numbers.add(str(int(number)))
            if not requested_record_numbers.issubset(available_record_numbers):
                return self._empty_response(
                    state="insufficient",
                    answer=self._not_found_answer(request.locale),
                    started_at=started_at,
                )

        if not self._requested_fact_is_present(
            effective_question,
            [item.evidence.quote for item in hydrated],
        ):
            return self._empty_response(
                state="insufficient",
                answer=self._not_found_answer(request.locale),
                started_at=started_at,
            )

        evidence = [
            item.evidence.model_copy(deep=True)
            for item in hydrated
        ]
        if self._is_filing_question(effective_question):
            evidence.sort(
                key=lambda item: (
                    item.metadata is None or item.metadata.kind != "guide",
                    item.chunk_id,
                )
            )
        low_confidence = False
        if self._answer_reranker is not None:
            evidence, best_score = self._answer_reranker.rerank(
                effective_question,
                evidence,
            )
            low_confidence = best_score < RERANKER_MIN_SCORE
            paired_status_evidence = (
                any(
                    item.status in {"draft", "pending"}
                    or "draft" in item.quote.casefold()
                    or "مسودة" in item.quote
                    for item in evidence
                )
                and any(
                    item.status == "superseded"
                    or "superseded" in item.quote.casefold()
                    or "استبدل" in item.quote
                    for item in evidence
                )
            )
            if low_confidence and not paired_status_evidence:
                return self._empty_response(
                    state="insufficient",
                    answer=self._not_found_answer(request.locale),
                    started_at=started_at,
                )
            if not evidence:
                return self._empty_response(
                    state="insufficient",
                    answer=self._not_found_answer(request.locale),
                    started_at=started_at,
                )
        generation_evidence = (
            evidence
            if request.task == "agreements" or self._is_conflict_question(effective_question)
            else evidence[: int(os.environ.get("CAVT_GENERATION_PASSAGES", "5"))]
        )
        current_version_question = self._is_current_version_question(
            effective_question
        )
        current_version = (
            self._current_approved_version(evidence, hydrated)
            if current_version_question
            else None
        )
        if current_version is not None and all(
            item.chunk_id != current_version.evidence.chunk_id
            for item in generation_evidence
        ):
            generation_evidence.append(current_version.evidence)
        guide_candidates = [
            item
            for item in hydrated
            if item.document.kind == "guide"
            and (item.document.status or "").casefold() == "approved"
        ]
        question_tokens = self._claim_tokens(effective_question)
        guide_document_ids = sorted(
            {item.document.id for item in guide_candidates}
        )
        filing_guide_document_id = max(
            guide_document_ids,
            key=lambda document_id: len(
                question_tokens
                & self._claim_tokens(
                    " ".join(
                        f"{item.document.title} {item.evidence.quote}"
                        for item in guide_candidates
                        if item.document.id == document_id
                    )
                )
            ),
            default=None,
        )
        filing_guide_evidence = [
            item.evidence
            for item in hydrated
            if item.document.id == filing_guide_document_id
        ]
        if filing_question:
            filing_guide_chunk_ids = {
                item.chunk_id for item in filing_guide_evidence
            }
            generation_evidence = filing_guide_evidence + [
                item
                for item in generation_evidence
                if item.chunk_id not in filing_guide_chunk_ids
            ]
        evidence_by_chunk_id = {
            item.chunk_id: item
            for item in generation_evidence
        }
        raw_result = self._answer_adapter.compose(
            request.task,
            effective_question,
            request.locale,
            generation_evidence,
        )
        try:
            result = self._validate_output(raw_result)
            result = self._validate_grounded_output(
                result,
                evidence_by_chunk_id,
                request.locale,
            )
        except InvalidAnswerGenerationOutput as exc:
            raw_adapter = (
                raw_result.answer_adapter
                if isinstance(raw_result, AnswerGenerationResult)
                else raw_result.get("answer_adapter")
                if isinstance(raw_result, dict)
                else None
            )
            if not (
                raw_adapter in {"gemini", "openai_compatible", "ollama"}
                and isinstance(
                    self._answer_adapter,
                    FallbackAnswerGenerationAdapter,
                )
            ):
                raise
            raw_result = MockAnswerGenerationAdapter().compose(
                request.task,
                effective_question,
                request.locale,
                generation_evidence,
            )
            result = self._validate_output(raw_result)
            result = self._validate_grounded_output(
                result,
                evidence_by_chunk_id,
                request.locale,
            ).model_copy(
                update={
                    "answer_adapter": "extractive",
                    "answer_model": None,
                    "fallback_reason": (
                        "Gemini response rejected by answer validation; "
                        f"extractive fallback used ({type(exc).__name__})."
                    ),
                }
            )
        if filing_question:
            result = self._include_complete_filing_guide(
                result,
                filing_guide_evidence,
            )
        if (
            request.task == "agreements"
            and raw_result.answer_adapter == "gemini"
            and raw_result.state == "answered"
        ):
            record_evidence: dict[str, AnswerEvidence] = {}
            for item in generation_evidence:
                metadata = item.metadata
                if metadata is None or metadata.kind not in {
                    "agreement", "meeting_minutes", "correspondence"
                }:
                    continue
                record_evidence.setdefault(metadata.id or str(item.document_id), item)
            supported_record_ids: set[str | None] = set()
            for claim in result.claims:
                for chunk_id in claim.chunk_ids:
                    selected = evidence_by_chunk_id.get(chunk_id)
                    if selected is not None and selected.metadata is not None:
                        supported_record_ids.add(selected.metadata.id)
            missing_records = [
                item
                for record_id, item in record_evidence.items()
                if record_id not in supported_record_ids
            ]
            if missing_records:
                source_claims = []
                for item in missing_records:
                    if self._claim_supported(item.quote, item.quote):
                        source_claims.append(
                            AnswerClaim(
                                text=item.quote.strip(),
                                chunk_ids=[item.chunk_id],
                            )
                        )
                result = result.model_copy(
                    update={
                        "state": "answered" if source_claims else result.state,
                        "claims": [*result.claims, *source_claims],
                    }
                )
            result = self._prefix_supported_record_dates(
                result,
                evidence_by_chunk_id,
                request.locale,
            )
            result = self._normalize_agreement_claim_dates(
                result,
                request.locale,
            )
            result = self._validate_grounded_output(
                result,
                evidence_by_chunk_id,
                request.locale,
            )
        if request.locale == "ar":
            result = self._format_arabic_answer_dates(result)
            result = self._validate_grounded_output(
                result,
                evidence_by_chunk_id,
                request.locale,
            )
            if (
                result.answer_adapter == "extractive"
                and result.state in {"answered", "conflict"}
                and result.claims
            ):
                result = result.model_copy(
                    update={
                        "answer": (
                            "تعذّرت الإجابة بالعربية؛ مقتطف المصدر: "
                            f"{result.answer}"
                        )
                    }
                )
        clarification_options = (
            self._clarification_options(evidence, hydrated)
            if result.state == "needs_clarification"
            else []
        )
        if low_confidence:
            conflict_claim_ids = {
                chunk_id
                for claim in result.claims
                for chunk_id in claim.chunk_ids
            }
            conflict_scores = [
                evidence_by_chunk_id[chunk_id].reranker_score or 0.0
                for chunk_id in conflict_claim_ids
            ]
            if (
                result.state != "conflict"
                or len(conflict_scores) < 2
                or any(
                    score < RERANKER_CONFLICT_MIN_SCORE
                    for score in conflict_scores
                )
            ):
                if current_version is None:
                    return self._empty_response(
                        state="insufficient",
                        answer=self._not_found_answer(request.locale),
                        started_at=started_at,
                    )
                result = result.model_copy(
                    update={
                        "state": "insufficient",
                        "answer": self._not_found_answer(request.locale),
                        "claims": [],
                        "warnings": [],
                    }
                )

        if current_version_question:
            result = self._anchor_current_version_answer(
                result,
                current_version,
                hydrated,
                request.locale,
            )

        referenced_ids = {
            chunk_id
            for claim in result.claims
            for chunk_id in claim.chunk_ids
        }
        referenced_ids.update(
            chunk_id
            for warning in result.warnings
            for chunk_id in warning.chunk_ids
        )
        answer_claim_ids = {
            chunk_id
            for claim in result.claims
            for chunk_id in claim.chunk_ids
        }
        resolved_document_ids = {
            item.document.id
            for item in hydrated
            if item.evidence.chunk_id in answer_claim_ids
        }
        if result.state == "answered" and len(resolved_document_ids) == 1:
            set_answer_context(
                user_id,
                document_id=next(iter(resolved_document_ids)),
                pending_question=effective_question,
            )
        else:
            clear_answer_context(user_id)
        citations_by_chunk_id: dict[int, str] = {}
        citations: list[AskCitation] = []
        for item in hydrated:
            chunk_id = item.evidence.chunk_id
            if chunk_id not in referenced_ids:
                continue
            citation_id = f"c{len(citations) + 1}"
            citations_by_chunk_id[chunk_id] = citation_id
            selected_evidence = evidence_by_chunk_id.get(chunk_id)
            if selected_evidence is None:
                raise InvalidAnswerGenerationOutput(
                    "The answer adapter referenced evidence outside this request."
                )
            citations.append(
                self._citation(
                    citation_id,
                    item,
                    selected_evidence.quote,
                    user_id=user_id,
                )
            )

        items = [
            AskItem(
                date=None,
                status=None,
                text=claim.text,
                citation_ids=[
                    citations_by_chunk_id[chunk_id]
                    for chunk_id in claim.chunk_ids
                ],
            )
            for claim in result.claims
        ]
        warnings = [
            AskWarning(
                code=warning.code,
                citation_ids=[
                    citations_by_chunk_id[chunk_id]
                    for chunk_id in warning.chunk_ids
                ],
                message=warning.message,
            )
            for warning in result.warnings
        ]
        return AskResponse(
            state=result.state,
            answer=result.answer,
            elapsed_ms=self._elapsed_ms(started_at),
            citations=citations,
            warnings=warnings,
            items=items,
            preview=None,
            answer_adapter=result.answer_adapter,
            answer_model=result.answer_model,
            fallback_reason=result.fallback_reason,
            clarification_options=clarification_options,
        )

    def _expand_authorized_partner_evidence(
        self,
        user_id: int,
        hydrated: list[HydratedEvidence],
        question: str,
    ) -> list[HydratedEvidence]:
        partner_names = {
            item.document.partner
            for item in hydrated
            if item.document.partner
        }
        if not partner_names:
            return hydrated
        question_key = normalize_arabic(question).casefold()
        mentioned = {
            partner
            for partner in partner_names
            if normalize_arabic(partner).casefold() in question_key
        }
        if mentioned:
            partner_names = mentioned
        expanded = [
            item for item in hydrated
            if item.document.partner in partner_names
        ]
        existing_chunk_ids = {item.evidence.chunk_id for item in expanded}
        rows = self._session.execute(
            select(Document, Chunk, DocumentPage)
            .join(Chunk, Chunk.document_id == Document.id)
            .outerjoin(
                DocumentPage,
                (DocumentPage.document_id == Chunk.document_id)
                & (DocumentPage.page_number == Chunk.page_number),
            )
            .where(
                Document.partner.in_(partner_names),
                document_access_condition(user_id, "read"),
            )
            .order_by(Document.date, Document.id, Chunk.page_number, Chunk.chunk_index)
        ).all()
        for document, chunk, page in rows:
            if chunk.id in existing_chunk_ids or not chunk.original_text.strip():
                continue
            existing_chunk_ids.add(chunk.id)
            expanded.append(
                HydratedEvidence(
                    chunk=chunk,
                    document=document,
                    evidence=build_answer_evidence(chunk, document, page),
                )
            )
        return expanded

    def _ask_followups(
        self,
        request: AskRequest,
        *,
        user_id: int,
        started_at: float,
    ) -> AskResponse:
        rows = self._session.execute(
            select(Document, Chunk)
            .outerjoin(Chunk, Chunk.document_id == Document.id)
            .where(
                Document.reply_required.is_(True),
                Document.replied_by_id.is_(None),
                Document.kind == "correspondence",
                or_(
                    Document.ingestion_status == "success",
                    Document.ingestion_status.is_(None),
                ),
                document_access_condition(user_id, "read"),
            )
            .order_by(Document.due_date, Document.id, Chunk.page_number, Chunk.chunk_index)
        ).all()
        by_document: dict[int, tuple[Document, Chunk | None]] = {}
        for document, chunk in rows:
            by_document.setdefault(document.id, (document, chunk))

        today = date.today()
        citations: list[AskCitation] = []
        items: list[AskItem] = []
        answer_lines: list[str] = []
        for document, chunk in by_document.values():
            display_title = document.title
            if request.locale == "ar" and not any(
                "\u0600" <= character <= "\u06ff" for character in document.title
            ):
                display_title = f"العنوان الأصلي: {document.title}"
            citation_ids: list[str] = []
            if chunk is not None and chunk.original_text.strip():
                citation_id = f"c{len(citations) + 1}"
                citations.append(
                    AskCitation(
                        id=citation_id,
                        document_id=document.source_record_id or document.id,
                        reference=document.reference,
                        page=chunk.page_number,
                        title=document.title,
                        source=document.source if document.source in {"diwan", "shared"} else None,
                        status=document.status,
                        date=document.date,
                        language=document.language,
                        version=document.version,
                        quote=chunk.original_text,
                        previous_versions=[],
                    )
                )
                citation_ids.append(citation_id)
            due_date = document.due_date
            if due_date is None:
                state = "unknown"
            elif due_date < today:
                state = "overdue"
            elif due_date <= today + timedelta(days=7):
                state = "due_soon"
            else:
                state = "open"
            status_key = (document.status or "").casefold()
            uncertain = (
                not status_key
                or status_key in {"unknown", "pending"}
                or status_key in {"closed", "resolved"}
            )
            record_id = document.source_record_id or document.reference or str(document.id)
            due_label = due_date.isoformat() if due_date else ("غير محدد" if request.locale == "ar" else "not set")
            if request.locale == "ar":
                state_label = {
                    "overdue": "متأخرة",
                    "due_soon": "قريبة الاستحقاق",
                    "open": "مفتوحة",
                    "unknown": "غير محدد",
                }[state]
                line = f"{record_id}: {display_title}؛ الاستحقاق {due_label}؛ الحالة {state_label}"
            else:
                line = f"{record_id}: {display_title}; due {due_label}; {state}"
            if uncertain:
                line += "؛ الحالة غير مؤكدة" if request.locale == "ar" else "; status uncertain"
            answer_lines.append(line)
            items.append(
                AskItem(
                    date=document.date,
                    status=document.status,
                    text=display_title,
                    citation_ids=citation_ids,
                    record_id=record_id,
                    due_date=due_date,
                    followup_state=state,
                    uncertain=uncertain,
                )
            )
        if not answer_lines:
            answer = "لا توجد مراسلات مفتوحة للمتابعة." if request.locale == "ar" else "There are no open correspondence items to follow up."
        else:
            answer = "\n".join(answer_lines)
        return AskResponse(
            state="answered" if items else "insufficient",
            answer=answer,
            elapsed_ms=self._elapsed_ms(started_at),
            citations=citations,
            warnings=[],
            items=items,
            preview=None,
            answer_adapter="database",
            answer_model=None,
            fallback_reason=None,
            clarification_options=[],
        )

    @staticmethod
    def _clarification_options(
        evidence: list[AnswerEvidence],
        hydrated: list[HydratedEvidence],
    ) -> list[AskClarificationOption]:
        documents = {
            item.evidence.chunk_id: item.document for item in hydrated
        }
        options: list[AskClarificationOption] = []
        seen: set[int] = set()
        for item in evidence:
            document = documents.get(item.chunk_id)
            if document is None or document.id in seen:
                continue
            seen.add(document.id)
            options.append(
                AskClarificationOption(
                    document_id=document.id,
                    record_id=document.source_record_id or document.reference,
                    title=document.title,
                    status=document.status,
                    date=document.date,
                )
            )
            if len(options) == 3:
                break
        return options if len(options) >= 2 else []

    def _hydrate_evidence(
        self,
        user_id: int,
        search_results: list[DocumentSearchResult],
    ) -> list[HydratedEvidence]:
        candidates: dict[int, DocumentSearchResult] = {}
        for result in search_results:
            candidates.setdefault(result.chunk_id, result)
        if not candidates:
            return []

        statement = (
            select(Chunk, Document, DocumentPage)
            .join(Document, Document.id == Chunk.document_id)
            .outerjoin(
                DocumentPage,
                (DocumentPage.document_id == Chunk.document_id)
                & (DocumentPage.page_number == Chunk.page_number),
            )
            .where(
                Chunk.id.in_(candidates),
                document_access_condition(user_id, "read"),
                or_(
                    Document.ingestion_status == "success",
                    Document.ingestion_status.is_(None),
                ),
            )
        )
        hydrated_rows = {
            chunk.id: (chunk, document, page)
            for chunk, document, page in self._session.execute(statement)
        }

        evidence: list[HydratedEvidence] = []
        for chunk_id, search_result in candidates.items():
            row = hydrated_rows.get(chunk_id)
            if row is None:
                continue
            chunk, document, page = row
            if document.id != search_result.document_id:
                continue
            quote = chunk.original_text
            if not quote.strip():
                continue
            item = build_answer_evidence(chunk, document, page)
            evidence.append(
                HydratedEvidence(
                    chunk=chunk,
                    document=document,
                    evidence=item,
                )
            )
        return evidence

    def _authorized_filing_guides(
        self,
        user_id: int,
    ) -> list[HydratedEvidence]:
        rows = self._session.execute(
            select(Chunk, Document, DocumentPage)
            .join(Document, Document.id == Chunk.document_id)
            .outerjoin(
                DocumentPage,
                (DocumentPage.document_id == Chunk.document_id)
                & (DocumentPage.page_number == Chunk.page_number),
            )
            .where(
                Document.kind == "guide",
                Document.status == "approved",
                document_access_condition(user_id, "read"),
                or_(
                    Document.ingestion_status == "success",
                    Document.ingestion_status.is_(None),
                ),
            )
            .order_by(Document.id, Chunk.page_number, Chunk.chunk_index)
            .limit(100)
        ).all()
        return [
            HydratedEvidence(
                chunk=chunk,
                document=document,
                evidence=build_answer_evidence(chunk, document, page),
            )
            for chunk, document, page in rows
            if chunk.original_text.strip()
        ]

    @staticmethod
    def _validate_output(raw_result: Any) -> AnswerGenerationResult:
        try:
            payload = (
                raw_result.model_dump(mode="python")
                if isinstance(raw_result, BaseModel)
                else raw_result
            )
            result = AnswerGenerationResult.model_validate(payload)
        except (TypeError, ValueError, ValidationError) as exc:
            raise InvalidAnswerGenerationOutput(
                "The answer adapter returned an invalid result."
            ) from exc

        if result.state == "answered" and (
            not result.answer.strip() or not result.claims
        ):
            raise InvalidAnswerGenerationOutput(
                "Answered output must contain an answer and grounded claims."
            )
        if result.state == "insufficient" and result.claims:
            raise InvalidAnswerGenerationOutput(
                "Insufficient output must not contain claims."
            )
        if result.state == "conflict" and len(result.claims) < 2:
            raise InvalidAnswerGenerationOutput(
                "Conflict output must contain claims from both sides."
            )
        if result.state == "needs_clarification" and (
            not result.answer.strip() or result.claims
        ):
            raise InvalidAnswerGenerationOutput(
                "Clarification output must contain a question and no claims."
            )
        return result

    @classmethod
    def _validate_grounded_output(
        cls,
        result: AnswerGenerationResult,
        evidence_by_chunk_id: dict[int, AnswerEvidence],
        locale: str,
    ) -> AnswerGenerationResult:
        referenced_chunk_ids = {
            chunk_id
            for claim in result.claims
            for chunk_id in claim.chunk_ids
        }
        referenced_chunk_ids.update(
            chunk_id
            for warning in result.warnings
            for chunk_id in warning.chunk_ids
        )
        if not referenced_chunk_ids.issubset(evidence_by_chunk_id):
            raise InvalidAnswerGenerationOutput(
                "The answer adapter referenced evidence outside this request."
            )
        if result.state == "insufficient":
            return result.model_copy(
                update={"answer": cls._not_found_answer(locale)}
            )

        if result.state == "needs_clarification":
            return result.model_copy(update={"answer": result.answer.strip()})

        supported_claims = []
        for claim in result.claims:
            supported_ids = [
                chunk_id
                for chunk_id in claim.chunk_ids
                if cls._claim_supported(
                    claim.text,
                    evidence_by_chunk_id[chunk_id].quote,
                    metadata_date=evidence_by_chunk_id[chunk_id].date,
                )
            ]
            if supported_ids:
                supported_claims.append(
                    claim.model_copy(update={"chunk_ids": supported_ids})
                )

        if not supported_claims or (
            result.state == "conflict" and len(supported_claims) < 2
        ):
            return result.model_copy(
                update={
                    "state": "insufficient",
                    "answer": cls._not_found_answer(locale),
                    "claims": [],
                    "warnings": [],
                }
            )

        expected_answer = " ".join(
            claim.text.strip()
            for claim in supported_claims
        )

        return result.model_copy(
            update={"claims": supported_claims, "answer": expected_answer}
        )

    @staticmethod
    def _normalize_agreement_claim_dates(
        result: AnswerGenerationResult,
        locale: str,
    ) -> AnswerGenerationResult:
        month_numbers = {
            "january": 1, "jan": 1, "يناير": 1,
            "february": 2, "feb": 2, "فبراير": 2,
            "march": 3, "mar": 3, "مارس": 3,
            "april": 4, "apr": 4, "أبريل": 4, "ابريل": 4,
            "may": 5, "مايو": 5,
            "june": 6, "jun": 6, "يونيو": 6,
            "july": 7, "jul": 7, "يوليو": 7,
            "august": 8, "aug": 8, "أغسطس": 8, "اغسطس": 8,
            "september": 9, "sep": 9, "سبتمبر": 9,
            "october": 10, "oct": 10, "أكتوبر": 10, "اكتوبر": 10,
            "november": 11, "nov": 11, "نوفمبر": 11,
            "december": 12, "dec": 12, "ديسمبر": 12,
        }
        month_pattern = "|".join(
            sorted(
                (re.escape(name) for name in month_numbers),
                key=len,
                reverse=True,
            )
        )
        date_pattern = re.compile(
            rf"(?<!\w)(?:(?P<day_first>\d{{1,2}})\s+(?P<month_first>{month_pattern})"
            rf"\s+(?P<year_first>\d{{4}})|(?P<month_second>{month_pattern})\s+"
            rf"(?P<day_second>\d{{1,2}}),?\s+(?P<year_second>\d{{4}}))(?!\d)",
            re.IGNORECASE,
        )
        iso_pattern = re.compile(
            r"(?<!\d)(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?!\d)"
        )
        arabic_digits = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")

        def normalize(text: str) -> str:
            ascii_text = text.translate(ARABIC_DIGIT_TRANSLATION)

            def replace(match: re.Match[str]) -> str:
                day = int(match.group("day_first") or match.group("day_second"))
                month_name = (
                    match.group("month_first") or match.group("month_second")
                ).casefold()
                year = int(match.group("year_first") or match.group("year_second"))
                month = month_numbers[month_name]
                iso_date = f"{year:04d}-{month:02d}-{day:02d}"
                return (
                    iso_date.translate(arabic_digits)
                    if locale == "ar"
                    else iso_date
                )

            normalized = date_pattern.sub(replace, ascii_text)

            def normalize_iso(match: re.Match[str]) -> str:
                year, month, day = (int(part) for part in match.groups())
                iso_date = f"{year:04d}-{month:02d}-{day:02d}"
                return (
                    iso_date.translate(arabic_digits)
                    if locale == "ar"
                    else iso_date
                )

            normalized = iso_pattern.sub(normalize_iso, normalized)
            if locale == "ar":
                normalized = re.sub(
                    r"(?<!\d)(\d{4})(?!\d)",
                    lambda match: match.group(1).translate(arabic_digits),
                    normalized,
                )
            return normalized

        claims = [
            claim.model_copy(update={"text": normalize(claim.text)})
            for claim in result.claims
        ]
        return result.model_copy(
            update={
                "claims": claims,
                "answer": (
                    " ".join(claim.text for claim in claims)
                    if claims
                    else result.answer
                ),
            }
        )

    @classmethod
    def _prefix_supported_record_dates(
        cls,
        result: AnswerGenerationResult,
        evidence_by_chunk_id: dict[int, AnswerEvidence],
        locale: str,
    ) -> AnswerGenerationResult:
        dated_claims = []
        for claim in result.claims:
            updated_claim = claim
            claim_numbers = cls._number_facts(claim.text)
            for chunk_id in claim.chunk_ids:
                evidence = evidence_by_chunk_id.get(chunk_id)
                if evidence is None or evidence.date is None:
                    continue
                date_text = evidence.date.isoformat()
                date_numbers = cls._number_facts(date_text)
                if date_numbers.issubset(claim_numbers):
                    continue
                prefix = (
                    f"بتاريخ {date_text}، "
                    if locale == "ar"
                    else f"Dated {date_text}, "
                )
                prefixed = updated_claim.model_copy(
                    update={"text": prefix + updated_claim.text.strip()}
                )
                if cls._claim_supported(
                    prefixed.text,
                    evidence.quote,
                    metadata_date=evidence.date,
                ):
                    updated_claim = prefixed
                    claim_numbers = cls._number_facts(updated_claim.text)
            dated_claims.append(updated_claim)
        return result.model_copy(update={"claims": dated_claims})

    @classmethod
    def _claim_supported(
        cls,
        claim: str,
        quote: str,
        *,
        metadata_date: date | None = None,
    ) -> bool:
        normalized_claim = cls._normalized_text(claim)
        normalized_quote = cls._normalized_text(quote)
        if not normalized_claim or not normalized_quote:
            return False

        claim_numbers = cls._number_facts(claim)
        quote_numbers = cls._number_facts(quote)
        verified_metadata_numbers = (
            cls._number_facts(metadata_date.isoformat())
            if metadata_date is not None
            else set()
        )
        if not claim_numbers.issubset(quote_numbers | verified_metadata_numbers):
            return False

        claim_ids = {
            value.upper()
            for value in RECORD_ID_PATTERN.findall(
                claim.translate(ARABIC_DIGIT_TRANSLATION)
            )
        }
        quote_ids = {
            value.upper()
            for value in RECORD_ID_PATTERN.findall(
                quote.translate(ARABIC_DIGIT_TRANSLATION)
            )
        }
        if not claim_ids.issubset(quote_ids):
            return False

        if not cls._status_facts(claim).issubset(cls._status_facts(quote)):
            return False

        claim_has_arabic = bool(re.search(r"[\u0600-\u06ff]", claim))
        quote_has_arabic = bool(re.search(r"[\u0600-\u06ff]", quote))
        if claim_has_arabic == quote_has_arabic:
            lexical_claim = claim
            if metadata_date is not None:
                lexical_claim = re.sub(
                    r"^(?:dated\s+\d{4}-\d{2}-\d{2},\s*|بتاريخ\s*"
                    r"\d{4}-\d{2}-\d{2}،\s*)",
                    "",
                    claim.translate(ARABIC_DIGIT_TRANSLATION),
                    count=1,
                    flags=re.IGNORECASE,
                )
            claim_tokens = cls._claim_tokens(lexical_claim)
            quote_tokens = cls._claim_tokens(quote)
            if claim_tokens:
                overlap = len(claim_tokens & quote_tokens) / len(claim_tokens)
                if overlap < 0.6:
                    return False
        return bool(
            claim_numbers
            or claim_ids
            or cls._status_facts(claim)
            or cls._claim_tokens(claim)
        )

    @staticmethod
    def _format_arabic_answer_dates(
        result: AnswerGenerationResult,
    ) -> AnswerGenerationResult:
        date_pattern = re.compile(r"(?<!\d)(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?!\d)")
        arabic_digits = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")

        def format_text(value: str) -> str:
            def replace(match: re.Match[str]) -> str:
                year, month, day = match.groups()
                return f"{year}-{int(month):02d}-{int(day):02d}".translate(arabic_digits)
            return date_pattern.sub(replace, value)

        claims = [claim.model_copy(update={"text": format_text(claim.text)}) for claim in result.claims]
        return result.model_copy(update={
            "claims": claims,
            "answer": " ".join(claim.text for claim in claims) if claims else result.answer,
        })

    @staticmethod
    def _is_filing_question(question: str) -> bool:
        if is_filing_metadata_question(question):
            return True
        normalized = normalize_arabic(question).casefold()
        markers = (
            "file", "filing", "folder", "classification guide", "archive",
            "ارشف", "مجلد", "التصنيف", "حفظ", "تحفظ",
        )
        return any(marker in normalized for marker in markers)

    @classmethod
    def _is_followups_question(cls, question: str) -> bool:
        normalized = cls._normalized_text(question)
        correspondence_terms = (
            "correspondence",
            "letter",
            "letters",
            "message",
            "messages",
            "مراسلة",
            "مراسلات",
        )
        action_terms = (
            "needs a reply",
            "need a reply",
            "needs reply",
            "require a reply",
            "requires a reply",
            "waiting for a reply",
            "awaiting a reply",
            "needs follow-up",
            "needs follow up",
            "require follow-up",
            "requires follow-up",
            "تحتاج",
            "تتطلب",
            "بحاجة",
            "تنتظر",
        )
        reply_terms = (
            "reply",
            "response",
            "follow-up",
            "follow up",
            "متابعة",
            "رد",
        )
        return (
            any(term in normalized for term in correspondence_terms)
            and any(term in normalized for term in action_terms)
            and any(term in normalized for term in reply_terms)
        )

    @staticmethod
    def _include_complete_filing_guide(
        result: AnswerGenerationResult,
        guide_evidence: list[AnswerEvidence],
    ) -> AnswerGenerationResult:
        claims = [
            AnswerClaim(text=item.quote.strip(), chunk_ids=[item.chunk_id])
            for item in guide_evidence
            if item.quote.strip()
        ]
        if not claims:
            return result
        return result.model_copy(
            update={
                "state": "answered",
                "answer": " ".join(claim.text for claim in claims),
                "claims": claims,
                "warnings": [
                    warning
                    for warning in result.warnings
                    if any(
                        claim.chunk_ids[0] in warning.chunk_ids
                        for claim in claims
                    )
                ],
            }
        )

    @classmethod
    def _is_current_version_question(cls, question: str) -> bool:
        normalized = cls._normalized_text(question)
        current_markers = (
            "current",
            "currently",
            "latest",
            "most recent",
            "effective",
            "in force",
            "حالي",
            "الآن",
            "الأحدث",
            "احدث",
            "ساري",
            "نافذ",
        )
        version_markers = ("version", "نسخة", "إصدار", "اصدار")
        approval_markers = (
            *STATUS_SYNONYMS["approved"],
        )
        has_current_marker = any(
            marker in normalized for marker in current_markers
        )
        return has_current_marker and (
            any(marker in normalized for marker in version_markers)
            or any(
                cls._normalized_text(marker) in normalized
                for marker in approval_markers
            )
        )

    @classmethod
    def _current_approved_version(
        cls,
        ranked_evidence: list[AnswerEvidence],
        hydrated: list[HydratedEvidence],
    ) -> HydratedEvidence | None:
        hydrated_by_chunk_id = {
            item.evidence.chunk_id: item
            for item in hydrated
        }
        candidates = [
            hydrated_by_chunk_id[ranked.chunk_id]
            for ranked in ranked_evidence
            if ranked.chunk_id in hydrated_by_chunk_id
            and (hydrated_by_chunk_id[ranked.chunk_id].document.status or "").casefold()
            in {"approved", "active"}
        ]
        if not candidates:
            return None
        superseded_families = {
            item.document.logical_document_id
            for item in hydrated
            if (item.document.status or "").casefold() == "superseded"
        }
        linked_candidates = [
            item
            for item in candidates
            if item.document.logical_document_id in superseded_families
        ]
        candidates = linked_candidates or candidates
        current_heads = [
            item
            for item in candidates
            if not any(
                child.document.supersedes_document_id == item.document.id
                for child in candidates
            )
        ]
        selected = (current_heads or candidates)[0]
        return HydratedEvidence(
            chunk=selected.chunk,
            document=selected.document,
            evidence=selected.evidence,
        )

    @classmethod
    def _anchor_current_version_answer(
        cls,
        result: AnswerGenerationResult,
        current_version: HydratedEvidence | None,
        hydrated: list[HydratedEvidence],
        locale: str,
    ) -> AnswerGenerationResult:
        if current_version is None:
            superseded_chunk_ids = {
                item.evidence.chunk_id
                for item in hydrated
                if (item.document.status or "").casefold() == "superseded"
            }
            if any(set(claim.chunk_ids) & superseded_chunk_ids for claim in result.claims):
                return result.model_copy(update={
                    "state": "insufficient",
                    "answer": cls._not_found_answer(locale),
                    "claims": [],
                    "warnings": [],
                })
            return result

        current_document = current_version.document
        current_ids = {
            item.evidence.chunk_id
            for item in hydrated
            if item.document.id == current_document.id
        }
        readable_documents = {item.document.id: item.document for item in hydrated}
        history_document_ids: set[int] = set()
        seen_document_ids = {current_document.id}
        previous_id = current_document.supersedes_document_id
        while previous_id is not None and previous_id not in seen_document_ids:
            seen_document_ids.add(previous_id)
            if previous_id not in readable_documents:
                break
            history_document_ids.add(previous_id)
            previous_id = readable_documents[previous_id].supersedes_document_id
        history_ids = {
            item.evidence.chunk_id
            for item in hydrated
            if item.document.id in history_document_ids
            or (
                item.document.logical_document_id == current_document.logical_document_id
                and (item.document.status or "").casefold() == "superseded"
            )
        }
        current_claims = [
            claim
            for claim in result.claims
            if set(claim.chunk_ids) and set(claim.chunk_ids) <= current_ids
        ]
        label = (
            "تاريخ إصدار سابق: "
            if locale == "ar"
            else "History from a previous version: "
        )
        history_claims = [
            claim.model_copy(update={"text": f"{label}{claim.text}"})
            for claim in result.claims
            if set(claim.chunk_ids) and set(claim.chunk_ids) <= history_ids
        ] if current_claims else []
        claims = [
            AnswerClaim(
                text=cls._current_version_metadata_sentence(current_document, locale),
                chunk_ids=[current_version.evidence.chunk_id],
            ),
            *current_claims,
            *history_claims,
        ]
        return result.model_copy(
            update={
                "state": "answered",
                "answer": " ".join(claim.text for claim in claims),
                "claims": claims,
                "warnings": [
                    warning for warning in result.warnings
                    if set(warning.chunk_ids) & current_ids
                ],
            }
        )

    @staticmethod
    def _current_version_metadata_sentence(
        document: Document,
        locale: str,
    ) -> str:
        version = document.version
        record_date = (
            document.date.isoformat() if document.date is not None else None
        )
        status = (document.status or "").casefold()
        if locale == "ar":
            arabic_digits = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
            status = "معتمد" if status == "approved" else "ساري"
            return (
                f"الإصدار الحالي: {document.title}؛ رقم الإصدار "
                f"{version.translate(arabic_digits)}؛ الحالة {status}؛ "
                f"التاريخ {record_date.translate(arabic_digits) if record_date else 'غير مسجل'}."
            )
        return (
            f"Current version: {document.title}; version {version}; "
            f"status {status}; date {record_date or 'not recorded'}."
        )

    @staticmethod
    def _is_conflict_question(question: str) -> bool:
        normalized = normalize_arabic(question).casefold()
        return any(
            marker in normalized
            for marker in (
                "compare", "comparison", "contrast", "contradict", "conflict",
                "قارن", "مقارنة", "التناقض", "المتعارض",
            )
        )

    @staticmethod
    def _number_facts(text: str) -> set[str]:
        normalized = text.translate(ARABIC_DIGIT_TRANSLATION)
        values = set()
        for match in NUMBER_FACT_PATTERN.findall(normalized):
            value = match.replace(",", "").replace("٬", "").replace("٫", ".")
            if value.endswith("."):
                value = value[:-1]
            if value:
                values.add(value.lstrip("0") or "0")
        return values

    @classmethod
    def _requested_fact_is_present(
        cls,
        question: str,
        quotes: list[str],
    ) -> bool:
        normalized_question = cls._normalized_text(question)
        normalized_quotes = [cls._normalized_text(quote) for quote in quotes]

        requirements = (
            (
                ("registration number", "vehicle registration", "license plate", "رقم تسجيل", "لوحة المركبة"),
                ("registration", "license plate", "plate number", "رقم تسجيل", "لوحة", "رقم ترخيص"),
            ),
            (
                ("confidential classification", "confidentiality class", "secret classification", "تصنيف السرية", "التصنيف السري"),
                ("confidential", "confidentiality", "classified", "secret", "سرية", "سري", "مصنف"),
            ),
            (
                ("amount", "financial value", "purchase amount", "cost", "price", "قيمة مالية", "مالي", "الحد المالي", "مبلغ", "تكلفة", "سعر"),
                ("amount", "total", "cost", "price", "value", "usd", "jod", "dinar", "dollar", "$", "دينار", "دولار", "قيمة", "مبلغ", "تكلفة", "سعر"),
            ),
            (
                ("who signed", "who approved", "signatory", "signer", "من وقع", "من وقّع", "الموقع"),
                ("signed", "signatory", "signer", "signature", "approved by", "authorized by", "وقع", "التوقيع", "الموقع"),
            ),
        )
        for question_cues, evidence_cues in requirements:
            normalized_question_cues = tuple(
                cls._normalized_text(cue) for cue in question_cues
            )
            normalized_evidence_cues = tuple(
                cls._normalized_text(cue) for cue in evidence_cues
            )
            if any(cue in normalized_question for cue in normalized_question_cues):
                if not any(
                    cue in quote
                    for quote in normalized_quotes
                    for cue in normalized_evidence_cues
                ):
                    return False
        return True

    @staticmethod
    def _status_facts(text: str) -> set[str]:
        normalized = AnswerOrchestrationService._normalized_text(text)
        statuses = set()
        for status, synonyms in STATUS_SYNONYMS.items():
            if any(
                re.search(
                    rf"(?<!\w){re.escape(AnswerOrchestrationService._normalized_text(synonym))}(?!\w)",
                    normalized,
                )
                for synonym in synonyms
            ):
                statuses.add(status)
        return statuses

    @staticmethod
    def _claim_tokens(text: str) -> set[str]:
        normalized = AnswerOrchestrationService._normalized_text(text)
        return {
            token
            for token in re.findall(r"[^\W_]+", normalized, flags=re.UNICODE)
            if len(token) > 1 and token not in CLAIM_STOPWORDS
        }

    def _citation(
        self,
        citation_id: str,
        item: HydratedEvidence,
        quote: str,
        *,
        user_id: int,
    ) -> AskCitation:
        document = item.document
        return AskCitation(
            id=citation_id,
            document_id=document.source_record_id or document.id,
            reference=document.reference,
            page=item.chunk.page_number,
            title=document.title,
            source=(
                document.source
                if document.source in {"diwan", "shared"}
                else None
            ),
            status=document.status,
            date=document.date,
            language=document.language,
            version=document.version,
            quote=quote,
            previous_versions=self._readable_previous_versions(
                item.document,
                user_id=user_id,
            ),
        )

    def _readable_previous_versions(
        self,
        document: Document,
        *,
        user_id: int,
    ) -> list[DocumentVersionResponse]:
        previous_versions: list[DocumentVersionResponse] = []
        seen_ids = {document.id}
        previous_id = document.supersedes_document_id
        while previous_id is not None and previous_id not in seen_ids:
            seen_ids.add(previous_id)
            previous = self._session.scalar(
                select(Document).where(
                    Document.id == previous_id,
                    document_access_condition(user_id, "read"),
                )
            )
            if previous is None:
                break
            previous_versions.append(
                DocumentVersionResponse(
                    document_id=previous.id,
                    source_record_id=previous.source_record_id,
                    version=previous.version,
                    title=previous.title,
                    status=previous.status,
                    date=previous.date,
                )
            )
            previous_id = previous.supersedes_document_id
        return previous_versions

    @staticmethod
    def _normalized_text(text: str) -> str:
        normalized = normalize_arabic(text.translate(ARABIC_DIGIT_TRANSLATION))
        return re.sub(
            r"\s+",
            " ",
            unicodedata.normalize("NFC", normalized),
        ).strip().casefold()

    @staticmethod
    def _not_found_answer(locale: str) -> str:
        if locale == "ar":
            return "لم نعثر على إجابة موثقة في مستنداتك."
        return "No verified answer found in your documents."

    @classmethod
    def _empty_response(
        cls,
        *,
        state: AnswerState,
        answer: str,
        started_at: float,
    ) -> AskResponse:
        return AskResponse(
            state=state,
            answer=answer,
            elapsed_ms=cls._elapsed_ms(started_at),
            citations=[],
            warnings=[],
            items=[],
            preview=None,
            answer_adapter=None,
            answer_model=None,
            fallback_reason=None,
        )

    @staticmethod
    def _elapsed_ms(started_at: float) -> int:
        return max(0, int((perf_counter() - started_at) * 1000))
