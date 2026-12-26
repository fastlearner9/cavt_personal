from collections.abc import Sequence
from functools import partial
from pathlib import Path

import pytest

from app.ai import AIIngestionAdapter, AIIngestionError, MockAIIngestionAdapter
from app.schemas import (
    DocumentIngestionRequest,
    DocumentMetadata,
    IngestionResult,
)
from app.services.fixtures import resolve_fixture_file
from app.services.ingestion import (
    DocumentIngestionService,
    DocumentIngestionServiceError,
)
from app.services.ingestion_persistence import DocumentIngestionPersistenceService


class RecordingPersistenceService(DocumentIngestionPersistenceService):
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def persist(
        self,
        request: DocumentIngestionRequest,
        result: IngestionResult,
        *,
        owner_id: int,
        actor_id: int | None = None,
        allowed_user_ids: Sequence[int] | None = None,
        allowed_role_ids: Sequence[int] | None = None,
    ) -> int:
        self.calls.append(
            {
                "request": request,
                "result": result,
                "owner_id": owner_id,
                "actor_id": actor_id,
                "allowed_user_ids": allowed_user_ids,
                "allowed_role_ids": allowed_role_ids,
            }
        )
        return 1


def make_request(
    source: str = "shared",
    file_ref: str = "sample-p2",
) -> DocumentIngestionRequest:
    return DocumentIngestionRequest(
        id="P2",
        version="2",
        source=source,
        title="Procurement v2",
        kind="procedure",
        reference="PR-02",
        family="procurement",
        file_ref=file_ref,
    )


def make_service(
    fixture_root: Path,
    adapter: AIIngestionAdapter | None = None,
    persistence_service: DocumentIngestionPersistenceService | None = None,
) -> DocumentIngestionService:
    return DocumentIngestionService(
        adapter=adapter if adapter is not None else MockAIIngestionAdapter(),
        persistence_service=(
            persistence_service
            if persistence_service is not None
            else RecordingPersistenceService()
        ),
        fixture_resolver=partial(
            resolve_fixture_file,
            fixture_root=fixture_root,
        ),
    )


def write_fixture(
    root: Path,
    source: str = "shared",
    name: str = "sample-p2",
) -> Path:
    source_directory = root / source
    source_directory.mkdir(parents=True, exist_ok=True)
    fixture = source_directory / f"{name}.pdf"
    fixture.write_bytes(b"temporary fixture")
    return fixture


def test_ingestion_service_resolves_fixture_and_returns_validated_result(
    tmp_path: Path,
) -> None:
    fixture = write_fixture(tmp_path)
    received: dict[str, object] = {}
    mock_adapter = MockAIIngestionAdapter()
    persistence_service = RecordingPersistenceService()

    class RecordingAdapter:
        def ingest(
            self,
            source: str,
            path: Path,
            metadata: DocumentMetadata,
        ) -> IngestionResult:
            received.update(source=source, path=path, metadata=metadata)
            return mock_adapter.ingest(source, path, metadata)

    service = make_service(
        tmp_path,
        RecordingAdapter(),
        persistence_service,
    )
    request = make_request()
    result = service.ingest(request, owner_id=42, actor_id=84)

    assert received["source"] == "shared"
    assert received["path"] == fixture.resolve()
    assert type(received["metadata"]) is DocumentMetadata
    assert received["metadata"].id == "P2"
    assert result.status == "partial"
    assert result.document_id == 1
    assert result.page_count == 1
    assert result.chunk_count == 1
    assert len(persistence_service.calls) == 1
    assert persistence_service.calls[0]["request"] == request
    persisted_result = persistence_service.calls[0]["result"]
    assert isinstance(persisted_result, IngestionResult)
    assert persisted_result.status == result.status
    assert len(persisted_result.pages) == result.page_count
    assert len(persisted_result.chunks) == result.chunk_count
    assert persistence_service.calls[0]["owner_id"] == 42
    assert persistence_service.calls[0]["actor_id"] == 84


def test_ingestion_service_rejects_unsupported_source(
    tmp_path: Path,
) -> None:
    request = DocumentIngestionRequest.model_construct(
        id="P2",
        title="Procurement v2",
        source="unsupported",
        file_ref="sample-p2",
    )

    with pytest.raises(
        DocumentIngestionServiceError,
        match="Fixture resolution failed: Unsupported fixture source",
    ):
        make_service(tmp_path).ingest(request, owner_id=42)


def test_ingestion_service_reports_missing_fixture(tmp_path: Path) -> None:
    (tmp_path / "shared").mkdir()

    with pytest.raises(
        DocumentIngestionServiceError,
        match="Fixture resolution failed: Fixture reference was not found",
    ):
        make_service(tmp_path).ingest(make_request(), owner_id=42)


def test_ingestion_service_reports_ai_processing_failure(tmp_path: Path) -> None:
    write_fixture(tmp_path)

    class FailingAdapter:
        def ingest(
            self,
            source: str,
            path: Path,
            metadata: DocumentMetadata,
        ) -> IngestionResult:
            raise AIIngestionError("mock processing failure")

    with pytest.raises(
        DocumentIngestionServiceError,
        match="AI ingestion failed",
    ) as error:
        make_service(tmp_path, FailingAdapter()).ingest(
            make_request(),
            owner_id=42,
        )

    assert isinstance(error.value.__cause__, AIIngestionError)


def test_ingestion_service_revalidates_ai_result(tmp_path: Path) -> None:
    write_fixture(tmp_path)

    class InvalidResultAdapter:
        def ingest(
            self,
            source: str,
            path: Path,
            metadata: DocumentMetadata,
        ) -> IngestionResult:
            return IngestionResult.model_construct(
                status="invalid",
                pages=[],
                chunks=[],
                warnings=[],
            )

    with pytest.raises(
        DocumentIngestionServiceError,
        match="invalid IngestionResult",
    ):
        make_service(tmp_path, InvalidResultAdapter()).ingest(
            make_request(),
            owner_id=42,
        )
