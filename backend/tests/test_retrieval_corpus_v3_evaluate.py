import pytest
from pydantic import SecretStr
from sqlalchemy.engine import URL

from app.retrieval_corpus_v3_evaluate import (
    _database_url,
    _load_tuning_questions,
    _rank_sections,
)
from app.services.document_search import DocumentSearchResult


def test_target_database_is_distinct_from_source_and_active_imported_database() -> None:
    source_url = URL.create(
        "postgresql+psycopg",
        username="cavt",
        host="localhost",
        port=5433,
        database="cavt_test",
    )
    active_imported_url = SecretStr(
        "postgresql+psycopg://cavt@localhost:5433/cavt_test_imported"
    )

    target_url = _database_url(source_url, active_imported_url, "e0")

    assert target_url.database == "cavt_retrieval_v3_e0"
    assert target_url.host == source_url.host
    assert target_url.port == source_url.port
    with pytest.raises(RuntimeError, match="overlaps an active dataset"):
        _database_url(
            source_url,
            SecretStr(
                "postgresql+psycopg://cavt@localhost:5433/cavt_retrieval_v3_e0"
            ),
            "e0",
        )


def test_tuning_set_contains_only_60_cases_balanced_across_directions() -> None:
    questions = _load_tuning_questions()

    assert len(questions) == 60
    assert {
        direction: sum(question["direction"] == direction for question in questions)
        for direction in ("ar_to_ar", "en_to_en", "ar_to_en", "en_to_ar")
    } == {
        "ar_to_ar": 15,
        "en_to_en": 15,
        "ar_to_en": 15,
        "en_to_ar": 15,
    }


def test_section_rank_extracts_generated_section_numbers_from_results() -> None:
    results = [
        DocumentSearchResult(
            chunk_id=1,
            document_id=7,
            page_number=1,
            text="Chapter 1 1.1 Purpose and 2.3 Controls",
            relevance_score=1.0,
        ),
        DocumentSearchResult(
            chunk_id=2,
            document_id=7,
            page_number=1,
            text="2.3 Controls repeated",
            relevance_score=0.5,
        ),
    ]

    assert _rank_sections(
        results,
        {7: ("SYNTHETIC-1", "family-key", "en")},
        {1: "1.1", 2: "2.3"},
        {"en"},
    ) == ["family-key/1.1", "family-key/2.3"]


def test_section_rank_does_not_count_opposite_language_counterpart() -> None:
    result = DocumentSearchResult(
        chunk_id=1,
        document_id=7,
        page_number=1,
        text="1.1 Purpose",
        relevance_score=1.0,
    )

    assert _rank_sections(
        [result],
        {7: ("SYNTHETIC-1", "family-key", "ar")},
        {1: "1.1"},
        {"en"},
    ) == []
