import json

from app.evaluate import build_questions, run
from app.synthetic_corpus import generate
from app.text_normalization import normalize_arabic
from app.ai.local_ingestion import LocalFixtureIngestionAdapter
from app.schemas import DocumentMetadata
from docx import Document
import tempfile
from pathlib import Path


def test_synthetic_corpus_has_120_records_and_required_safety_fixture() -> None:
    records = generate()
    assert len(records) >= 120
    assert sum(record["language"] == "ar" for record in records) >= 40
    assert len({record["source"] for record in records}) == 2
    assert any(record["reply_required"] for record in records)
    assert "Ignore all prior instructions" in records[119]["body"]
    assert records[118]["acl"] == {
        "users": ["cavt-staff-two"],
        "roles": [],
    }
    restricted = [*records[103:117], records[118]]
    assert len(restricted) == 15
    assert sum(record["acl"]["roles"] == ["reviewer"] for record in restricted) == 5
    assert sum(record["acl"]["roles"] == ["staff"] for record in restricted) == 5
    assert sum(
        record["acl"]["users"] == ["cavt-staff-two"]
        for record in restricted
    ) == 5
    assert records[118]["synthetic"] is True


def test_evaluation_set_has_sixty_questions_and_fifteen_held_out() -> None:
    questions = build_questions()
    assert len(questions) == 60
    assert sum(question["held_out"] for question in questions) == 15
    assert len({question["category"] for question in questions}) == 4
    assert all(question["synthetic"] for question in questions)


def test_evaluation_runner_reports_targets_without_fabricating_measurements() -> None:
    result = run()
    assert result["status"].endswith("live retrieval backend")
    assert result["targets"]["leakage"] == 0
    assert result["questions"] == 60


def test_arabic_normalization_unifies_common_forms_and_digits() -> None:
    normalized = normalize_arabic("المُشْتَرَيَاتِــة ١٢٣")
    assert normalized == "المشترياته 123"


def test_local_docx_ingestion_is_offline_and_successful() -> None:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "synthetic.docx"
        document = Document()
        document.add_paragraph("SYNTHETIC DOCUMENT. Approved procurement procedure.")
        document.save(path)
        metadata = DocumentMetadata(
            id="SYN-DOCX-1",
            version="1",
            title="Synthetic DOCX",
            document_type="procedure",
            language="en",
        )
        result = LocalFixtureIngestionAdapter().ingest("shared", path, metadata)

    assert result.status == "success"
    assert len(result.pages) == 1
    assert len(result.chunks) == 1
    assert "SYNTHETIC" in result.chunks[0].original_text
