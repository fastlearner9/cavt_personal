import csv
import json
from pathlib import Path

from docx import Document

from app.folder_import import load_manifest
from app.retrieval_corpus_v3 import generate_corpus


def test_synthetic_retrieval_corpus_builds_bilingual_versions_and_splits(
    tmp_path: Path,
) -> None:
    root = tmp_path / "synthetic-corpus"
    tuning_path = tmp_path / "tuning.jsonl"
    confirmation_path = tmp_path / "confirmation.jsonl"

    files = generate_corpus(
        root,
        tuning_path=tuning_path,
        confirmation_path=confirmation_path,
    )

    rows, errors, unlisted = load_manifest(root)
    assert files.document_count == 24
    assert files.tuning_count == 60
    assert files.confirmation_count == 20
    assert len(rows) == 24
    assert errors == []
    assert unlisted == 0
    assert {row.language for row in rows} == {"ar", "en"}
    assert {row.version for row in rows} == {"1", "2"}
    assert len({row.family for row in rows}) == 6
    assert sum(row.status == "approved" for row in rows) == 12
    assert sum(row.status == "draft" for row in rows) == 12
    rows_by_id = {row.record_id: row for row in rows}
    for row in rows:
        if row.version == "2":
            assert row.supersedes is not None
            prior = rows_by_id[row.supersedes]
            assert prior.version == "1"
            assert prior.family == row.family
            assert prior.language == row.language

    with tuning_path.open(encoding="utf-8") as handle:
        tuning = [json.loads(line) for line in handle]
    assert len(tuning) == 60
    assert {
        direction: sum(question["direction"] == direction for question in tuning)
        for direction in ("ar_to_ar", "en_to_en", "ar_to_en", "en_to_ar")
    } == {
        "ar_to_ar": 15,
        "en_to_en": 15,
        "ar_to_en": 15,
        "en_to_ar": 15,
    }
    assert all(
        question["expected_document_ids"] and question["expected_section_ids"]
        for question in tuning
    )
    assert len({question["id"] for question in tuning}) == 60
    assert len({question["query"] for question in tuning}) == 60
    assert all(
        question["expected_document_ids"][0] in rows_by_id
        and question["expected_section_ids"][0].startswith(
            rows_by_id[question["expected_document_ids"][0]].family + "/"
        )
        for question in tuning
    )
    assert confirmation_path.is_file()

    with (root / "manifest.csv").open(newline="", encoding="utf-8") as handle:
        english_row = next(
            row for row in csv.DictReader(handle) if row["language"] == "en"
        )
    document = Document(root / english_row["path"])
    assert any("Chapter 1" in paragraph.text for paragraph in document.paragraphs)
    assert any("1.1" in paragraph.text for paragraph in document.paragraphs)
    assert sum("Purpose" in paragraph.text for paragraph in document.paragraphs) == 4
    assert sum(
        len(paragraph.text.split()) for paragraph in document.paragraphs
    ) > 900
    assert len(document.tables) == 16
