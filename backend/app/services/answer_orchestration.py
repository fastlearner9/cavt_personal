import re
import unicodedata
from dataclasses import dataclass
from time import perf_counter
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.ai.answer import (
    AnswerEvidence,
    AnswerGenerationAdapter,
    AnswerGenerationResult,
)
from app.auth import document_access_condition
from app.models import Chunk, Document, DocumentPage
from app.schemas import (
    AnswerState,
    AskCitation,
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
from app.ai.answer_reranker import (
    RERANKER_CONFLICT_MIN_SCORE,
    RERANKER_MIN_SCORE,
    CrossEncoderAnswerReranker,
)

DOCUMENT_REFERENCE_PATTERN = re.compile(
    r"\b[A-Z][A-Z0-9]{0,15}-\d{1,8}(?:-[A-Z0-9]+)*\b",
    re.IGNORECASE,
)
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

        search_service = self._search_service_factory()
        search_results = search_service.search(
            request.question,
            user_id=user_id,
            limit=10,
            offset=0,
        )
        hydrated = self._hydrate_evidence(user_id, search_results)
        if not hydrated:
            return self._empty_response(
                state="insufficient",
                answer=self._not_found_answer(request.locale),
                started_at=started_at,
            )

        explicit_references = {
            reference.casefold()
            for reference in DOCUMENT_REFERENCE_PATTERN.findall(
                request.question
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
            for match in RECORD_NUMBER_PATTERN.finditer(request.question)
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

        evidence = [
            item.evidence.model_copy(deep=True)
            for item in hydrated
        ]
        low_confidence = False
        if self._answer_reranker is not None:
            evidence, best_score = self._answer_reranker.rerank(
                request.question,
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
        evidence_by_chunk_id = {
            item.chunk_id: item
            for item in evidence
        }
        raw_result = self._answer_adapter.compose(
            request.task,
            request.question,
            request.locale,
            evidence,
        )
        result = self._validate_output(raw_result)
        result = self._validate_grounded_output(
            result,
            evidence_by_chunk_id,
            request.locale,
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
                return self._empty_response(
                    state="insufficient",
                    answer=self._not_found_answer(request.locale),
                    started_at=started_at,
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
        )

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

        supported_claims = []
        for claim in result.claims:
            supported_ids = [
                chunk_id
                for chunk_id in claim.chunk_ids
                if cls._normalized_text(claim.text)
                in cls._normalized_text(
                    evidence_by_chunk_id[chunk_id].quote
                )
            ]
            if not supported_ids:
                raise InvalidAnswerGenerationOutput(
                    "Every answer claim must appear in an authorized passage."
                )
            supported_claims.append(
                claim.model_copy(update={"chunk_ids": supported_ids})
            )

        expected_answer = " ".join(
            claim.text.strip()
            for claim in supported_claims
        )
        if cls._normalized_text(result.answer) != cls._normalized_text(
            expected_answer
        ):
            raise InvalidAnswerGenerationOutput(
                "The answer must contain only its supported claims."
            )
        return result.model_copy(
            update={"claims": supported_claims, "answer": expected_answer}
        )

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
        return re.sub(
            r"\s+",
            " ",
            unicodedata.normalize("NFC", text),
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
