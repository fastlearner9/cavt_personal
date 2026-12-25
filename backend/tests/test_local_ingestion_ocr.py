from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features

from app.ai.local_ingestion import LocalFixtureIngestionAdapter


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

    assert result.status == "partial"
    assert result.pages[0].weak_ocr is True
    assert result.pages[0].ocr_confidence is not None
    assert 0 <= result.pages[0].ocr_confidence < 0.8
    assert "vehicle maintenance logs" in result.pages[0].original_text.casefold()
    assert result.chunks[0].weak_ocr is True
    assert any("OCR" in warning for warning in result.warnings)
