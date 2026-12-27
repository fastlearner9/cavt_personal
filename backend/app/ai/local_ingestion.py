import csv
import hashlib
import io
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

from app.ai.azure_ocr import AzureDocumentIntelligenceOCR
from app.ai.ingestion import AIIngestionError
from app.ai.search_e5 import MultilingualE5QueryEmbeddingAdapter
from app.schemas import (
    DocumentChunkIngestion,
    DocumentMetadata,
    DocumentPageIngestion,
    IngestionResult,
)

SECTION_HEADING_PATTERN = re.compile(r"^\s*(\d+(?:\.\d+)+)\s+(.+)$")


class LocalFixtureIngestionAdapter:
    """Offline local fixture parser for PDF and DOCX MVP ingestion."""

    def __init__(
        self,
        embedding_adapter: MultilingualE5QueryEmbeddingAdapter | None = None,
        *,
        ocr_provider: str = "tesseract",
        azure_endpoint: str | None = None,
        azure_key: str | None = None,
        azure_ocr: AzureDocumentIntelligenceOCR | None = None,
    ) -> None:
        self._embedding_adapter = (
            embedding_adapter or MultilingualE5QueryEmbeddingAdapter()
        )
        self._ocr_provider = ocr_provider.casefold()
        if self._ocr_provider not in {"tesseract", "azure"}:
            raise AIIngestionError("OCR_PROVIDER must be tesseract or azure.")
        self._azure_ocr = azure_ocr
        if self._ocr_provider == "azure" and self._azure_ocr is None:
            if not azure_endpoint or not azure_key:
                raise AIIngestionError(
                    "Azure OCR provider requires endpoint and key configuration."
                )
            self._azure_ocr = AzureDocumentIntelligenceOCR(
                azure_endpoint,
                azure_key,
            )

    def ingest(
        self,
        source: str,
        path: Path,
        metadata: DocumentMetadata,
    ) -> IngestionResult:
        section_chunks: list[tuple[str, str]] = []
        try:
            if path.suffix.casefold() == ".docx":
                pages, section_chunks = self._extract_docx(path)
            else:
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

        weak_pages = sum(page.weak_ocr for page in pages)
        chunk_texts: list[tuple[int, str, bool, str | None]] = []
        if section_chunks:
            chunk_texts.extend(
                (1, text, False, locator)
                for locator, text in section_chunks
            )
        else:
            for page in pages:
                words = page.original_text.split()
                if not words:
                    continue
                for start in range(0, len(words), 300):
                    window = words[start : start + 300]
                    text = " ".join(window)
                    chunk_texts.append(
                        (page.page_number, text, page.weak_ocr, None)
                    )

        embeddings = []
        if chunk_texts:
            try:
                embeddings = self._embedding_adapter.embed_passages(
                    [text for _, text, _, _ in chunk_texts]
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
                locator=locator,
                original_text=text,
                normalized_text=text.casefold(),
                embedding=embedding,
                embedding_model=self._embedding_adapter.model_name,
                weak_ocr=weak_ocr,
            )
            for (page_number, text, weak_ocr, locator), embedding in zip(
                chunk_texts,
                embeddings,
                strict=True,
            )
        ]

        if weak_pages:
            has_unrecognized_pages = any(
                page.weak_ocr and not page.original_text.strip()
                for page in pages
            )
            status = "partial" if has_unrecognized_pages else "success"
            warnings = [
                "One or more pages used OCR and have lower confidence; verify "
                "their text against the original scan."
            ]
            if has_unrecognized_pages:
                warnings.append(
                    "One or more scanned pages returned no OCR text and were not indexed."
                )
        else:
            status = "success"
            warnings = []
        return IngestionResult(
            status=status,
            pages=pages,
            chunks=chunks,
            warnings=warnings,
        )

    def _extract_pages(self, path: Path) -> list[DocumentPageIngestion]:
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            try:
                from pypdf import PdfReader
            except ImportError as exc:
                raise AIIngestionError("pypdf is not installed.") from exc
            return self._extract_pdf_pages(path, PdfReader)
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
        if suffix == ".txt":
            text = path.read_text(encoding="utf-8-sig")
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

    @staticmethod
    def _extract_docx(
        path: Path,
    ) -> tuple[list[DocumentPageIngestion], list[tuple[str, str]]]:
        try:
            from docx import Document
            from docx.oxml.table import CT_Tbl
            from docx.oxml.text.paragraph import CT_P
            from docx.table import Table
            from docx.text.paragraph import Paragraph
        except ImportError as exc:
            raise AIIngestionError("python-docx is not installed.") from exc

        document = Document(str(path))
        page_text: list[str] = []
        section_chunks: list[tuple[str, str]] = []
        chapter_heading = ""
        section_locator: str | None = None
        section_heading = ""
        section_body: list[str] = []

        def finish_section() -> None:
            if section_locator is None:
                return
            context = [item for item in (chapter_heading, section_heading) if item]
            section_chunks.append(
                (
                    section_locator,
                    "\n".join([*context, *section_body]).strip(),
                )
            )

        for child in document.element.body.iterchildren():
            if isinstance(child, CT_P):
                paragraph = Paragraph(child, document)
                text = paragraph.text.strip()
                if not text:
                    continue
                page_text.append(text)
                style_name = paragraph.style.name if paragraph.style else ""
                if style_name == "Heading 1":
                    finish_section()
                    section_locator = None
                    section_heading = ""
                    section_body = []
                    chapter_heading = text
                elif style_name == "Heading 2":
                    match = SECTION_HEADING_PATTERN.match(text)
                    if match:
                        finish_section()
                        section_locator = match.group(1)
                        section_heading = text
                        section_body = []
                    elif section_locator is not None:
                        section_body.append(text)
                elif section_locator is not None:
                    section_body.append(text)
            elif isinstance(child, CT_Tbl):
                table = Table(child, document)
                table_text = "\n".join(
                    " | ".join(cell.text.strip() for cell in row.cells)
                    for row in table.rows
                ).strip()
                if table_text:
                    page_text.append(table_text)
                    if section_locator is not None:
                        section_body.append(table_text)

        finish_section()
        full_text = "\n".join(page_text)
        if not full_text.strip():
            return [], []
        return [
            DocumentPageIngestion(
                page_number=1,
                original_text=full_text,
                weak_ocr=False,
            )
        ], section_chunks

    def _extract_pdf_pages(self, path: Path, reader_type: type) -> list[DocumentPageIngestion]:
        reader = reader_type(str(path))
        pages = []
        scanned_pages = []
        for number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            if len(text.strip()) < 20:
                scanned_pages.append(number)
                pages.append(
                    DocumentPageIngestion(
                        page_number=number,
                        original_text="",
                        weak_ocr=True,
                        ocr_confidence=0.0,
                    )
                )
            else:
                pages.append(
                    DocumentPageIngestion(
                        page_number=number,
                        original_text=text,
                        weak_ocr=False,
                        ocr_confidence=1.0,
                    )
                )

        if not scanned_pages:
            return pages
        if self._ocr_provider == "azure":
            try:
                from pypdf import PdfWriter
            except ImportError as exc:
                raise AIIngestionError("pypdf is not installed.") from exc
            original_hash = hashlib.sha256(path.read_bytes()).hexdigest()
            for page_number in scanned_pages:
                one_page = io.BytesIO()
                writer = PdfWriter()
                writer.add_page(reader.pages[page_number - 1])
                writer.write(one_page)
                recognized, confidence = self._azure_ocr.read_pdf_page(
                    original_hash,
                    page_number,
                    one_page.getvalue(),
                )
                page = pages[page_number - 1]
                page.original_text = recognized
                page.weak_ocr = confidence < 0.8 or not recognized
                page.ocr_confidence = confidence
                page.ocr_provider = "azure-document-intelligence"
            return pages
        renderer = shutil.which("pdftoppm")
        tesseract = shutil.which("tesseract")
        if renderer is None or tesseract is None:
            raise AIIngestionError(
                "Scanned PDF ingestion requires local pdftoppm and Tesseract."
            )

        with tempfile.TemporaryDirectory(prefix="cavt-ocr-") as directory:
            for page_number in scanned_pages:
                prefix = Path(directory) / f"page-{page_number}"
                try:
                    rendered = subprocess.run(
                        [
                            renderer,
                            "-f",
                            str(page_number),
                            "-l",
                            str(page_number),
                            "-r",
                            "300",
                            "-png",
                            "-singlefile",
                            str(path),
                            str(prefix),
                        ],
                        check=False,
                        capture_output=True,
                        timeout=60,
                    )
                except subprocess.TimeoutExpired as exc:
                    raise AIIngestionError(
                        f"Rendering scanned PDF page {page_number} timed out."
                    ) from exc
                if rendered.returncode != 0:
                    raise AIIngestionError(
                        f"Rendering scanned PDF page {page_number} failed."
                    )

                image_path = prefix.with_suffix(".png")
                try:
                    recognized = subprocess.run(
                        [
                            tesseract,
                            str(image_path),
                            "stdout",
                            "-l",
                            "ara+eng",
                            "--psm",
                            "3",
                            "tsv",
                        ],
                        check=False,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=60,
                    )
                except subprocess.TimeoutExpired as exc:
                    raise AIIngestionError(
                        f"OCR of scanned PDF page {page_number} timed out."
                    ) from exc
                if recognized.returncode != 0:
                    raise AIIngestionError(
                        f"OCR of scanned PDF page {page_number} failed."
                    )

                rows = csv.DictReader(io.StringIO(recognized.stdout), delimiter="\t")
                words = []
                confidences = []
                for row in rows:
                    word = (row.get("text") or "").strip()
                    if not word:
                        continue
                    words.append(word)
                    try:
                        confidence = float(row.get("conf", "-1"))
                    except ValueError:
                        continue
                    if confidence >= 0:
                        confidences.append(confidence / 100)
                page = pages[page_number - 1]
                page.original_text = " ".join(words)
                page.weak_ocr = True
                page.ocr_provider = "tesseract"
                page.ocr_confidence = (
                    min(0.79, sum(confidences) / len(confidences))
                    if confidences
                    else 0.0
                )
        return pages
