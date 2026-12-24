from pathlib import Path

import pytest

from app.ai import AIIngestionAdapter, MockAIIngestionAdapter
from app.schemas import DocumentMetadata, IngestionResult


@pytest.fixture
def document_metadata() -> DocumentMetadata:
    return DocumentMetadata(
        id="P2",
        version="2",
        title="Procurement v2",
        document_type="procedure",
        reference="PR-02",
        family="procurement",
    )


def test_mock_adapter_implements_the_ai_ingestion_interface() -> None:
    assert isinstance(MockAIIngestionAdapter(), AIIngestionAdapter)


@pytest.mark.parametrize("source", ["diwan", "shared"])
def test_mock_adapter_returns_valid_deterministic_ingestion_result(
    source: str,
    document_metadata: DocumentMetadata,
    tmp_path: Path,
) -> None:
    adapter = MockAIIngestionAdapter()
    nonexistent_path = tmp_path / "not-read-by-mock.pdf"

    result = adapter.ingest(source, nonexistent_path, document_metadata)

    assert isinstance(result, IngestionResult)
    assert IngestionResult.model_validate(result.model_dump()) == result
    assert result.status == "partial"
    assert result.pages[0].original_text == (
        f"Mock placeholder for {source} document {document_metadata.id}."
    )
    assert result.pages[0].weak_ocr is True
    assert result.chunks[0].embedding_model == "mock-not-generated"
    assert result.chunks[0].weak_ocr is True
    assert len(result.chunks[0].embedding) == 384
    assert all(value in {0.0, 1.0} for value in result.chunks[0].embedding)
    assert "no OCR or real embeddings" in result.warnings[0]
    assert adapter.ingest(source, nonexistent_path, document_metadata) == result


def test_mock_adapter_rejects_unsupported_logical_source(
    document_metadata: DocumentMetadata,
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="Unsupported ingestion source"):
        MockAIIngestionAdapter().ingest(
            "external",
            tmp_path / "unused.pdf",
            document_metadata,
        )
