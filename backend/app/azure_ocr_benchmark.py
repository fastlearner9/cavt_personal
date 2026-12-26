from __future__ import annotations

import hashlib
import io

from PIL import Image

from app.ai.azure_ocr import AzureDocumentIntelligenceOCR
from app.config import settings
from app.ocr_benchmark import (
    DPI,
    FONT_PATH,
    GROUND_TRUTH,
    PAGE_TYPES,
    _degrade,
    _normalize_for_cer,
    _render_page,
    levenshtein,
)


def run(provider: AzureDocumentIntelligenceOCR) -> dict:
    from PIL import ImageFont

    font = ImageFont.truetype(str(FONT_PATH), 54)
    characters = errors = words = word_errors = 0
    page_results = []
    for page_number, truth in enumerate(GROUND_TRUTH, start=1):
        image = _degrade(_render_page(truth, font), page_number)
        buffer = io.BytesIO()
        image.save(buffer, format="PDF", resolution=DPI)
        page_bytes = buffer.getvalue()
        page_hash = hashlib.sha256(page_bytes).hexdigest()
        recognized, confidence = provider.read_pdf_page(page_hash, 1, page_bytes)
        expected = _normalize_for_cer(truth)
        actual = _normalize_for_cer(recognized)
        expected_words = expected.split()
        actual_words = actual.split()
        page_char_errors = levenshtein(expected, actual)
        page_word_errors = levenshtein(expected_words, actual_words)
        characters += len(expected)
        errors += page_char_errors
        words += len(expected_words)
        word_errors += page_word_errors
        page_results.append({
            "page": page_number,
            "type": PAGE_TYPES[page_number - 1],
            "confidence": round(confidence, 4),
            "character_errors": page_char_errors,
            "word_errors": page_word_errors,
            "empty": not actual,
        })
    return {
        "provider": "azure-document-intelligence-prebuilt-read",
        "pages": len(GROUND_TRUTH),
        "character_error_rate": round(errors / characters, 4),
        "word_error_rate": round(word_errors / words, 4),
        "empty_pages": [page["page"] for page in page_results if page["empty"]],
        "page_results": page_results,
    }


if __name__ == "__main__":
    if settings.azure_document_intelligence_endpoint is None or settings.azure_document_intelligence_key is None:
        raise SystemExit("Azure Document Intelligence credentials are not configured.")
    import json
    try:
        provider = AzureDocumentIntelligenceOCR(
            settings.azure_document_intelligence_endpoint,
            settings.azure_document_intelligence_key.get_secret_value(),
        )
        print(json.dumps(run(provider), ensure_ascii=False))
    except Exception as exc:
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        raise SystemExit(1) from None

