from collections.abc import Callable, Sequence
from pathlib import Path

from pydantic import ValidationError

from app.ai.ingestion import AIIngestionAdapter, AIIngestionError
from app.schemas import (
    DocumentIngestionRequest,
    DocumentIngestionResponse,
    DocumentMetadata,
    IngestionResult,
)
from app.services.fixtures import FixtureResolutionError, resolve_fixture_file
from app.services.ingestion_persistence import (
    DocumentIngestionPersistenceError,
    DocumentIngestionPersistenceService,
)


FixtureResolver = Callable[[str, str], Path]


class DocumentIngestionServiceError(RuntimeError):
    """Raised when fixture resolution or AI ingestion fails."""


class DocumentIngestionService:
    def __init__(
        self,
        adapter: AIIngestionAdapter,
        persistence_service: DocumentIngestionPersistenceService,
        fixture_resolver: FixtureResolver = resolve_fixture_file,
    ) -> None:
        self._adapter = adapter
        self._persistence_service = persistence_service
        self._fixture_resolver = fixture_resolver

    def ingest(
        self,
        request: DocumentIngestionRequest,
        *,
        owner_id: int,
        actor_id: int | None = None,
    ) -> DocumentIngestionResponse:
        try:
            path = self._fixture_resolver(request.source, request.file_ref)
        except FixtureResolutionError as exc:
            raise DocumentIngestionServiceError(
                f"Fixture resolution failed: {exc}"
            ) from exc
        return self.ingest_path(
            request,
            path,
            owner_id=owner_id,
            actor_id=actor_id,
        )

    def ingest_path(
        self,
        request: DocumentIngestionRequest,
        path: Path,
        *,
        owner_id: int,
        actor_id: int | None = None,
        allowed_user_ids: Sequence[int] | None = None,
        allowed_role_ids: Sequence[int] | None = None,
    ) -> DocumentIngestionResponse:
        metadata = DocumentMetadata.model_validate(
            request.model_dump(exclude={"source", "file_ref"})
        )
        try:
            result = self._adapter.ingest(request.source, path, metadata)
        except AIIngestionError as exc:
            raise DocumentIngestionServiceError(
                "AI ingestion failed."
            ) from exc

        result_data = (
            result.model_dump(mode="python")
            if isinstance(result, IngestionResult)
            else result
        )
        try:
            validated_result = IngestionResult.model_validate(result_data)
        except ValidationError as exc:
            raise DocumentIngestionServiceError(
                "AI adapter returned an invalid IngestionResult."
            ) from exc

        try:
            document_id = self._persistence_service.persist(
                request,
                validated_result,
                owner_id=owner_id,
                actor_id=actor_id,
                allowed_user_ids=allowed_user_ids,
                allowed_role_ids=allowed_role_ids,
            )
        except DocumentIngestionPersistenceError as exc:
            raise DocumentIngestionServiceError(
                f"Document ingestion persistence failed: {exc}"
            ) from exc

        return DocumentIngestionResponse(
            document_id=document_id,
            status=validated_result.status,
            page_count=len(validated_result.pages),
            chunk_count=len(validated_result.chunks),
            warnings=validated_result.warnings,
        )
