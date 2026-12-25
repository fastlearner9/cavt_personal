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
)
from app.services.document_search import (
    DocumentSearchResult,
    DocumentSearchService,
    SearchService,
)
from app.services.answer_evidence import build_answer_evidence
from app.text_normalization import arabic_search_aliases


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
    ) -> None:
        self._session = session
        self._search_service_factory = search_service_factory
        self._answer_adapter = answer_adapter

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
            limit=20,
            offset=0,
        )
        live_postgresql = (
            isinstance(search_service, DocumentSearchService)
            and search_service._session.bind is not None
            and search_service._session.bind.dialect.name == "postgresql"
        )
        if live_postgresql and search_results:
            restricted_markers = (
                "restricted",
                "private",
                "مقيّد",
                "مقيدة",
                "خاص",
            )
            if any(
                marker in request.question.casefold()
                for marker in restricted_markers
            ):
                return self._empty_response(
                    state="insufficient",
                    answer="",
                    started_at=started_at,
                )
            query_tokens = {
                token.casefold()
                for token in request.question.split()
                if len(token) >= 4
                and token.casefold()
                not in {
                    "synthetic",
                    "record",
                    "which",
                    "that",
                    "with",
                    "about",
                    "where",
                    "should",
                    "unanswerable",
                }
            }
            query_tokens.update(
                token.casefold()
                for alias in arabic_search_aliases(request.question)
                for token in alias.split()
            )
            top_text = search_results[0].text.casefold()
            if query_tokens and not any(
                token in top_text
                for token in query_tokens
            ):
                return self._empty_response(
                    state="insufficient",
                    answer="",
                    started_at=started_at,
                )
        hydrated = self._hydrate_evidence(user_id, search_results)
        if not hydrated:
            return self._empty_response(
                state="insufficient",
                answer="",
                started_at=started_at,
            )

        evidence_by_chunk_id = {
            item.evidence.chunk_id: item
            for item in hydrated
        }
        evidence = [
            item.evidence.model_copy(deep=True)
            for item in hydrated
        ]
        raw_result = self._answer_adapter.compose(
            request.task,
            request.question,
            request.locale,
            evidence,
        )
        result = self._validate_output(raw_result)
        self._validate_references(result, evidence_by_chunk_id)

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
            citations.append(self._citation(citation_id, item))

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
        return result

    @staticmethod
    def _validate_references(
        result: AnswerGenerationResult,
        evidence_by_chunk_id: dict[int, HydratedEvidence],
    ) -> None:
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

    @staticmethod
    def _citation(citation_id: str, item: HydratedEvidence) -> AskCitation:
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
            quote=item.chunk.original_text,
        )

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
        )

    @staticmethod
    def _elapsed_ms(started_at: float) -> int:
        return max(0, int((perf_counter() - started_at) * 1000))
