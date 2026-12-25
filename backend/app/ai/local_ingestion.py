from pathlib import Path
from uuid import uuid4

from app.ai.ingestion import AIIngestionError
from app.ai.search_e5 import MultilingualE5QueryEmbeddingAdapter
from app.schemas import (
    DocumentChunkIngestion,
    DocumentMetadata,
    DocumentPageIngestion,
    IngestionResult,
)


class LocalFixtureIngestionAdapter:
    """Offline local fixture parser for PDF and DOCX MVP ingestion."""

    def __init__(
        self,
        embedding_adapter: MultilingualE5QueryEmbeddingAdapter | None = None,
    ) -> None:
        self._embedding_adapter = (
            embedding_adapter or MultilingualE5QueryEmbeddingAdapter()
        )

    def ingest(
        self,
        source: str,
        path: Path,
        metadata: DocumentMetadata,
    ) -> IngestionResult:
        try:
            pages = self._extract_pages(path)
        except Exception as exc:
            raise AIIngestionError("Local fixture parsing failed.") from exc

        if not pages:
            return IngestionResult(
                status="failed",
                pages=[],
                chunks=[],
                warnings=["No text or supported pages could be extracted."],
            )

        weak_pages = sum(not page.original_text.strip() for page in pages)
        chunk_texts: list[tuple[int, str, bool]] = []
        for page in pages:
            words = page.original_text.split()
            if not words:
                continue
            for start in range(0, len(words), 300):
                window = words[start : start + 300]
                text = " ".join(window)
                chunk_texts.append((page.page_number, text, page.weak_ocr))

        embeddings = []
        if chunk_texts:
            try:
                embeddings = self._embedding_adapter.embed_passages(
                    [text for _, text, _ in chunk_texts]
                )
            except (OSError, RuntimeError, ValueError) as exc:
                raise AIIngestionError(
                    "Local E5 passage embedding failed."
                ) from exc
        if len(embeddings) != len(chunk_texts):
            raise AIIngestionError(
                "Local E5 passage embedding returned an unexpected count."
            )

        chunks = [
            DocumentChunkIngestion(
                chunk_id=str(uuid4()),
                page_number=page_number,
                original_text=text,
                normalized_text=text.casefold(),
                embedding=embedding,
                embedding_model=self._embedding_adapter.model_name,
                weak_ocr=weak_ocr,
            )
            for (page_number, text, weak_ocr), embedding in zip(
                chunk_texts,
                embeddings,
                strict=True,
            )
        ]

        if weak_pages:
            status = "partial"
            warnings = [
                "One or more pages had weak or missing text and require OCR review."
            ]
        else:
            status = "success"
            warnings = []
        return IngestionResult(
            status=status,
            pages=pages,
            chunks=chunks,
            warnings=warnings,
        )

    @staticmethod
    def _extract_pages(path: Path) -> list[DocumentPageIngestion]:
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            try:
                from pypdf import PdfReader
            except ImportError as exc:
                raise AIIngestionError("pypdf is not installed.") from exc
            reader = PdfReader(str(path))
            pages = []
            for number, page in enumerate(reader.pages, start=1):
                text = page.extract_text() or ""
                weak = len(text.strip()) < 20
                pages.append(
                    DocumentPageIngestion(
                        page_number=number,
                        original_text=text,
                        weak_ocr=weak,
                    )
                )
            return pages
        if suffix == ".docx":
            try:
                from docx import Document
            except ImportError as exc:
                raise AIIngestionError("python-docx is not installed.") from exc
            document = Document(str(path))
            text = "\n".join(
                paragraph.text for paragraph in document.paragraphs if paragraph.text
            )
            if not text.strip():
                return []
            return [
                DocumentPageIngestion(
                    page_number=1,
                    original_text=text,
                    weak_ocr=False,
                )
            ]
        raise AIIngestionError("Unsupported fixture file type.")
