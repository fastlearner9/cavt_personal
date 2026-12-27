from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features
from docx import Document

from app.ai.local_ingestion import LocalFixtureIngestionAdapter
from app.schemas import DocumentMetadata


class FixedPassageEmbedder:
    model_name = "synthetic-test-embedder"

    def embed_passages(self, passages: list[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * 383 for _passage in passages]


def test_scanned_bilingual_pdf_is_ocr_marked_and_lower_confidence(
    tmp_path: Path,
) -> None:
    assert features.check("raqm")
    image = Image.new("RGB", (1800, 650), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        52,
        layout_engine=ImageFont.Layout.RAQM,
    )
    draw.text(
        (100, 100),
        "Vehicle maintenance logs are filed in the fleet archive.",
        font=font,
        fill="black",
    )
    draw.text(
        (1650, 250),
        "سجلات صيانة المركبات تحفظ في أرشيف الأسطول.",
        font=font,
        fill="black",
        direction="rtl",
        language="ar",
    )
    pdf_path = tmp_path / "synthetic-scan.pdf"
    image.save(pdf_path, "PDF", resolution=300)

    result = LocalFixtureIngestionAdapter(
        FixedPassageEmbedder()
    ).ingest(
        "shared",
        pdf_path,
        {
            "id": "SYN-OCR-001",
            "version": "1",
            "title": "Synthetic bilingual scanned guide",
            "document_type": "guide",
            "language": "ar",
        },
    )

    assert result.status == "success"
    assert result.pages[0].weak_ocr is True
    assert result.pages[0].ocr_confidence is not None
    assert 0 <= result.pages[0].ocr_confidence < 0.8
    assert "vehicle maintenance logs" in result.pages[0].original_text.casefold()
    assert result.chunks[0].weak_ocr is True
    assert any("OCR" in warning for warning in result.warnings)


def test_unrecognized_scanned_page_remains_partial(tmp_path: Path) -> None:
    image = Image.new("RGB", (500, 300), "white")
    pdf_path = tmp_path / "synthetic-blank-scan.pdf"
    image.save(pdf_path, "PDF", resolution=300)

    result = LocalFixtureIngestionAdapter(
        FixedPassageEmbedder()
    ).ingest(
        "shared",
        pdf_path,
        {
            "id": "SYN-OCR-002",
            "version": "1",
            "title": "Synthetic blank scanned page",
            "document_type": "guide",
            "language": "en",
        },
    )

    assert result.status == "partial"
    assert result.pages[0].weak_ocr is True
    assert result.pages[0].original_text == ""
    assert result.chunks == []


def test_plain_text_file_is_ingested_as_utf8_page(tmp_path: Path) -> None:
    path = tmp_path / "synthetic-arabic.txt"
    text = "نص اصطناعي للاختبار المحلي."
    path.write_text(text, encoding="utf-8")

    result = LocalFixtureIngestionAdapter(FixedPassageEmbedder()).ingest(
        "shared",
        path,
        {
            "id": "SYN-TXT-001",
            "version": "1",
            "title": "Synthetic Arabic text",
            "document_type": "txt",
            "language": "ar",
        },
    )

    assert result.status == "success"
    assert result.pages[0].original_text == text
    assert result.pages[0].weak_ocr is False
    assert result.chunks[0].original_text == text


def test_numbered_docx_sections_keep_chapter_context_tables_and_locators(
    tmp_path: Path,
) -> None:
    path = tmp_path / "synthetic-policy.docx"
    document = Document()
    document.add_heading("Synthetic policy", level=0)
    document.add_heading("Chapter 1: Governance", level=1)
    document.add_heading("1.1 Purpose", level=2)
    document.add_paragraph("Synthetic section one text.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Synthetic table control"
    table.cell(0, 1).text = "section-one-table-value"
    document.add_heading("1.2 Records", level=2)
    document.add_paragraph("Synthetic section two text.")
    document.add_heading("Chapter 2: Review", level=1)
    document.add_heading("2.1 Purpose", level=2)
    document.add_paragraph("Synthetic repeated subsection name.")
    document.save(path)

    result = LocalFixtureIngestionAdapter(FixedPassageEmbedder()).ingest(
        "shared",
        path,
        DocumentMetadata(
            id="SYNTHETIC-DOCX",
            version="1",
            title="Synthetic policy",
            document_type="policy",
        ),
    )

    assert result.status == "success"
    assert len(result.chunks) == 3
    assert [chunk.locator for chunk in result.chunks] == ["1.1", "1.2", "2.1"]
    assert "Chapter 1: Governance" in result.chunks[0].original_text
    assert "1.1 Purpose" in result.chunks[0].original_text
    assert "section-one-table-value" in result.chunks[0].original_text
    assert "Chapter 2: Review" in result.chunks[2].original_text
    assert "section-one-table-value" in result.pages[0].original_text


def test_azure_page_ocr_keeps_provider_and_uses_cache_by_file_hash(tmp_path: Path) -> None:
    class FakeAzureOCR:
        def __init__(self):
            self.calls = []

        def read_pdf_page(self, file_hash, page_number, page_pdf):
            self.calls.append((file_hash, page_number, page_pdf))
            return "synthetic scanned text", 0.92

    image = Image.new("RGB", (1800, 650), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 52)
    draw.text((100, 100), "Synthetic scanned page", font=font, fill="black")
    path = tmp_path / "azure-synthetic.pdf"
    image.save(path, "PDF", resolution=300)
    azure = FakeAzureOCR()
    adapter = LocalFixtureIngestionAdapter(
        FixedPassageEmbedder(), ocr_provider="azure", azure_ocr=azure
    )
    metadata = {
        "id": "SYN-AZURE-001", "version": "1", "title": "Synthetic scan",
        "document_type": "memo", "language": "en",
    }
    first = adapter.ingest("shared", path, metadata)
    second = adapter.ingest("shared", path, metadata)
    assert first.pages[0].original_text == "synthetic scanned text"
    assert first.pages[0].ocr_provider == "azure-document-intelligence"
    assert first.pages[0].ocr_confidence == 0.92
    assert len(azure.calls) == 2
    assert second.pages[0].ocr_provider == "azure-document-intelligence"
