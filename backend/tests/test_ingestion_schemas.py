from datetime import date

import pytest
from pydantic import ValidationError

from app.schemas import (
    DocumentIngestionRequest,
    IngestionResult,
)


def valid_request_payload(source: str = "shared") -> dict[str, object]:
    return {
        "id": "P2",
        "version": "2",
        "source": source,
        "reference": "PR-02",
        "title": "Procurement v2",
        "family": "procurement",
        "language": "en",
        "department": "operations",
        "status": "approved",
        "date": "2026-06-12",
        "kind": "procedure",
        "supersedes": "P1",
        "due_date": "2026-07-12",
        "closed_by": "P3",
        "partner": "Example Partner",
        "file_ref": "sample-p2",
        "content_hash": "a" * 64,
    }


def valid_result_payload() -> dict[str, object]:
    return {
        "status": "success",
        "pages": [
            {
                "page_number": 2,
                "original_text": "Version 2 is approved.",
                "weak_ocr": False,
            }
        ],
        "chunks": [
            {
                "chunk_id": "P2-page-2-chunk-0",
                "page_number": 2,
                "original_text": "Version 2 is approved.",
                "normalized_text": "Version 2 is approved.",
                "embedding": [0.125] * 384,
                "embedding_model": "intfloat/multilingual-e5-small",
                "weak_ocr": False,
            }
        ],
        "warnings": [],
    }


@pytest.mark.parametrize("source", ["diwan", "shared"])
def test_document_ingestion_request_accepts_contract_sources(
    source: str,
) -> None:
    request = DocumentIngestionRequest.model_validate(
        valid_request_payload(source)
    )

    assert request.source == source
    assert request.id == "P2"
    assert request.version == "2"
    assert request.document_type == "procedure"
    assert request.date == date(2026, 6, 12)
    assert request.file_ref == "sample-p2"
    assert "pages" not in request.model_fields_set
    assert "chunks" not in request.model_fields_set


@pytest.mark.parametrize("status", ["success", "partial", "failed"])
def test_ingestion_result_accepts_ingestion_statuses(
    status: str,
) -> None:
    payload = valid_result_payload()
    payload["status"] = status
    result = IngestionResult.model_validate(payload)

    assert result.status == status
    assert result.pages[0].page_number == 2
    assert result.chunks[0].embedding_model == "intfloat/multilingual-e5-small"
    assert len(result.chunks[0].embedding) == 384


def test_document_ingestion_request_rejects_unsupported_source() -> None:
    payload = valid_request_payload("archive")

    with pytest.raises(ValidationError):
        DocumentIngestionRequest.model_validate(payload)


@pytest.mark.parametrize(
    "file_ref",
    ["/etc/passwd", "../../outside.pdf", r"..\outside.pdf", "records/P2.pdf"],
)
def test_document_ingestion_request_rejects_filesystem_paths(
    file_ref: str,
) -> None:
    payload = valid_request_payload()
    payload["file_ref"] = file_ref

    with pytest.raises(ValidationError):
        DocumentIngestionRequest.model_validate(payload)


def test_document_ingestion_request_rejects_client_supplied_file_path() -> None:
    payload = valid_request_payload()
    payload["file_path"] = "/etc/passwd"

    with pytest.raises(ValidationError):
        DocumentIngestionRequest.model_validate(payload)


def test_document_ingestion_request_rejects_pipeline_output_fields() -> None:
    payload = valid_request_payload()
    payload["pages"] = []

    with pytest.raises(ValidationError):
        DocumentIngestionRequest.model_validate(payload)


def test_ingestion_result_rejects_unsupported_status() -> None:
    payload = valid_result_payload()
    payload["status"] = "queued"

    with pytest.raises(ValidationError):
        IngestionResult.model_validate(payload)


@pytest.mark.parametrize(
    "field",
    ["id", "version", "source", "title", "file_ref"],
)
def test_document_ingestion_request_requires_core_fields(field: str) -> None:
    payload = valid_request_payload()
    del payload[field]

    with pytest.raises(ValidationError):
        DocumentIngestionRequest.model_validate(payload)


def test_document_ingestion_request_requires_document_type_or_kind() -> None:
    payload = valid_request_payload()
    del payload["kind"]

    with pytest.raises(ValidationError):
        DocumentIngestionRequest.model_validate(payload)


@pytest.mark.parametrize("field", ["status", "pages", "chunks", "warnings"])
def test_ingestion_result_requires_contract_fields(field: str) -> None:
    payload = valid_result_payload()
    del payload[field]

    with pytest.raises(ValidationError):
        IngestionResult.model_validate(payload)


@pytest.mark.parametrize("dimension", [383, 385])
def test_ingestion_result_rejects_incorrect_embedding_dimensions(
    dimension: int,
) -> None:
    payload = valid_result_payload()
    payload["chunks"][0]["embedding"] = [0.125] * dimension

    with pytest.raises(ValidationError):
        IngestionResult.model_validate(payload)


def test_ingestion_result_rejects_non_finite_embedding_values() -> None:
    payload = valid_result_payload()
    payload["chunks"][0]["embedding"][0] = float("nan")

    with pytest.raises(ValidationError):
        IngestionResult.model_validate(payload)
