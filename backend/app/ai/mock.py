from pathlib import Path

from app.schemas import (
    DocumentChunkIngestion,
    DocumentMetadata,
    DocumentPageIngestion,
    IngestionResult,
)


MOCK_EMBEDDING = (1.0,) + (0.0,) * 383


class MockAIIngestionAdapter:
    """Return deterministic placeholders without reading or analyzing the file."""

    def ingest(
        self,
        source: str,
        path: Path,
        metadata: DocumentMetadata,
    ) -> IngestionResult:
        if not isinstance(source, str) or source not in {"diwan", "shared"}:
            raise ValueError("Unsupported ingestion source.")

        text = f"Mock placeholder for {source} document {metadata.id}."
        page = DocumentPageIngestion(
            page_number=1,
            original_text=text,
            weak_ocr=True,
        )
        chunk = DocumentChunkIngestion(
            chunk_id="mock-chunk-1",
            page_number=1,
            original_text=text,
            normalized_text=text,
            embedding=list(MOCK_EMBEDDING),
            embedding_model="mock-not-generated",
            weak_ocr=True,
        )
        return IngestionResult(
            status="partial",
            pages=[page],
            chunks=[chunk],
            warnings=["Mock output only; no OCR or real embeddings were generated."],
        )
