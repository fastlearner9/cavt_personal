from datetime import date

import pytest
from pydantic import ValidationError

from app.ai import AnswerGenerationAdapter, MockAnswerGenerationAdapter
from app.ai.answer import (
    AnswerEvidence,
    AnswerGenerationResult,
    FilingReport,
)


def _evidence(
    chunk_id: int,
    *,
    quote: str = "Version 2 is approved.",
    weak_ocr: bool = False,
) -> AnswerEvidence:
    return AnswerEvidence(
        chunk_id=chunk_id,
        document_id="P2",
        page=2,
        quote=quote,
        weak_ocr=weak_ocr,
        date=date(2026, 6, 12),
        status="approved",
        metadata={"source": "shared", "reference": "PR-02"},
    )


def test_mock_answer_adapter_implements_the_interface() -> None:
    assert isinstance(MockAnswerGenerationAdapter(), AnswerGenerationAdapter)


def test_mock_returns_a_deterministic_grounded_result() -> None:
    adapter = MockAnswerGenerationAdapter()
    evidence = [
        _evidence(14, quote="Version 2 is approved."),
        _evidence(29, quote="A separate permitted passage."),
    ]

    result = adapter.compose(
        task="search",
        question="Which procedure is approved?",
        locale="en",
        evidence=evidence,
    )

    assert result == adapter.compose(
        task="search",
        question="Which procedure is approved?",
        locale="en",
        evidence=evidence,
    )
    assert result.answer == evidence[0].quote
    assert result.state == "answered"
    assert [claim.chunk_ids for claim in result.claims] == [[14]]
    supplied_ids = {item.chunk_id for item in evidence}
    assert all(
        chunk_id in supplied_ids
        for claim in result.claims
        for chunk_id in claim.chunk_ids
    )
    assert result.warnings == []


def test_mock_returns_insufficient_for_empty_evidence() -> None:
    result = MockAnswerGenerationAdapter().compose(
        task="search",
        question="What was approved?",
        locale="en",
        evidence=[],
    )

    assert result.answer == ""
    assert result.state == "insufficient"
    assert result.claims == []


def test_mock_warns_when_selected_evidence_has_weak_ocr() -> None:
    result = MockAnswerGenerationAdapter().compose(
        task="agreements",
        question="What does the scan say?",
        locale="ar",
        evidence=[_evidence(6, weak_ocr=True)],
    )

    assert result.warnings[0].code == "weak_ocr"
    assert result.warnings[0].chunk_ids == [6]


def test_mock_ranks_the_most_relevant_grounded_passage() -> None:
    result = MockAnswerGenerationAdapter().compose(
        task="search",
        question="Where are training reports filed?",
        locale="en",
        evidence=[
            _evidence(6, quote="The procurement procedure requires supplier checks."),
            _evidence(
                7,
                quote="Training reports are filed in /Demo/Training/Reports.",
            ),
        ],
    )

    assert result.answer.startswith("Training reports")
    assert [claim.chunk_ids for claim in result.claims] == [[7]]


def test_mock_adapter_preserves_cross_encoder_reranker_order() -> None:
    adapter = MockAnswerGenerationAdapter()
    weaker = _evidence(
        6,
        quote="The procurement procedure requires supplier checks.",
    ).model_copy(update={"reranker_score": 0.2})
    stronger = _evidence(
        7,
        quote="Training reports are filed in /Demo/Training/Reports.",
    ).model_copy(update={"reranker_score": 0.9})

    result = adapter.compose(
        task="search",
        question="Where are training reports filed?",
        locale="en",
        evidence=[weaker, stronger],
    )

    assert result.answer == stronger.quote
    assert [claim.chunk_ids for claim in result.claims] == [[7]]


def test_mock_adapter_does_not_override_reranker_with_title_overlap() -> None:
    title_match = _evidence(
        6,
        quote="The previous schedule was filed in the archive.",
    ).model_copy(
        update={
            "reranker_score": 0.2,
            "metadata": {
                "title": "Training report filing guide",
                "reference": "REF-6",
            },
        }
    )
    supported = _evidence(
        7,
        quote="Training reports are filed in /Demo/Training/Reports.",
    ).model_copy(update={"reranker_score": 0.9})

    result = MockAnswerGenerationAdapter().compose(
        task="search",
        question="Where are training reports filed?",
        locale="en",
        evidence=[title_match, supported],
    )

    assert result.answer == supported.quote
    assert [claim.chunk_ids for claim in result.claims] == [[7]]


def test_mock_conflict_answer_cites_two_different_status_passages() -> None:
    draft = _evidence(
        117,
        quote="Synthetic contradiction: procurement approval is still draft.",
    )
    superseded = _evidence(
        119,
        quote="Synthetic contradiction: procurement approval was superseded.",
    )
    superseded.status = "superseded"

    result = MockAnswerGenerationAdapter().compose(
        task="search",
        question="Compare the draft approval with the archived superseded decision.",
        locale="en",
        evidence=[draft, superseded],
    )

    assert "still draft" in result.answer
    assert "was superseded" in result.answer
    assert result.state == "conflict"
    assert [claim.chunk_ids for claim in result.claims] == [[117], [119]]


def test_agreement_task_returns_partner_evidence_in_date_order() -> None:
    agreement = _evidence(
        121,
        quote="The signed agreement requires quarterly service summaries.",
    ).model_copy(
        update={
            "date": date(2026, 4, 4),
            "metadata": _evidence(121).metadata.model_copy(
                update={
                    "partner": "Partner Delta",
                    "title": "Partner Delta agreement",
                }
            ),
        }
    )
    minutes = _evidence(
        122,
        quote="The meeting minutes confirm the quarterly reporting schedule.",
    ).model_copy(
        update={
            "date": date(2026, 4, 18),
            "metadata": _evidence(122).metadata.model_copy(
                update={
                    "partner": "Partner Delta",
                    "title": "Partner Delta minutes",
                }
            ),
        }
    )
    correspondence = _evidence(
        123,
        quote="Partner Delta confirmed receipt of the review calendar.",
    ).model_copy(
        update={
            "date": date(2026, 4, 22),
            "metadata": _evidence(123).metadata.model_copy(
                update={
                    "partner": "Partner Delta",
                    "title": "Partner Delta correspondence",
                }
            ),
        }
    )

    result = MockAnswerGenerationAdapter().compose(
        task="agreements",
        question="What did Partner Delta agree about service summaries?",
        locale="en",
        evidence=[correspondence, agreement, minutes],
    )

    assert result.state == "answered"
    assert result.answer == " ".join(
        [agreement.quote, minutes.quote, correspondence.quote]
    )
    assert [claim.chunk_ids for claim in result.claims] == [
        [121],
        [122],
        [123],
    ]


def test_mock_conflict_does_not_pair_different_topics() -> None:
    draft = _evidence(
        117,
        quote="The vehicle inspection permit remains a draft.",
        ).model_copy(update={"status": "draft", "reranker_score": 0.9})
    superseded = _evidence(
        119,
        quote="The procurement approval procedure was superseded.",
        ).model_copy(update={"status": "superseded", "reranker_score": 0.8})

    result = MockAnswerGenerationAdapter().compose(
        task="search",
        question="Compare the vehicle permit draft with the old procurement decision.",
        locale="en",
        evidence=[draft, superseded],
    )

    assert result.state == "insufficient"
    assert result.claims == []


def test_mock_conflict_answer_handles_arabic_compare_question() -> None:
    draft = _evidence(
        117,
        quote="Synthetic contradiction: procurement approval is still draft.",
    )
    superseded = _evidence(
        119,
        quote="Synthetic contradiction: procurement approval was superseded.",
    )
    superseded.status = "superseded"

    result = MockAnswerGenerationAdapter().compose(
        task="search",
        question="قارن بين السجل المسودة والقرار المؤرشف.",
        locale="ar",
        evidence=[draft, superseded],
    )

    assert result.state == "conflict"
    assert [claim.chunk_ids for claim in result.claims] == [[117], [119]]


def test_mock_superseded_question_prefers_superseded_passage() -> None:
    superseded = _evidence(
        119,
        quote="Synthetic contradiction: procurement approval was superseded.",
    )
    superseded.status = "superseded"
    draft = _evidence(
        117,
        quote="Synthetic contradiction: procurement approval is still draft.",
    )

    result = MockAnswerGenerationAdapter().compose(
        task="search",
        question="Which archived decision says approval was replaced?",
        locale="en",
        evidence=[draft, superseded],
    )

    assert result.answer.startswith("Synthetic contradiction")
    assert [claim.chunk_ids for claim in result.claims] == [[119]]


def test_mock_superseded_question_overrides_cross_encoder_order() -> None:
    approved = _evidence(
        1,
        quote="The latest approved procedure remains active.",
    ).model_copy(update={"reranker_score": 0.9})
    superseded = _evidence(
        119,
        quote="The prior procedure was replaced.",
    ).model_copy(update={"reranker_score": 0.2})
    superseded.status = "superseded"

    result = MockAnswerGenerationAdapter().compose(
        task="search",
        question="Which archived decision says the prior procedure was replaced?",
        locale="en",
        evidence=[approved, superseded],
    )

    assert result.answer == superseded.quote
    assert [claim.chunk_ids for claim in result.claims] == [[119]]


def test_mock_prefers_current_status_when_reranker_scores_are_near_tied() -> None:
    superseded = _evidence(
        119,
        quote="The previous filing rule lists the training category.",
    ).model_copy(update={"status": "superseded", "reranker_score": 0.9578})
    approved = _evidence(
        118,
        quote="The approved filing guide lists the training category.",
    ).model_copy(update={"status": "approved", "reranker_score": 0.9525})

    result = MockAnswerGenerationAdapter().compose(
        task="search",
        question="What category applies to training reports?",
        locale="en",
        evidence=[superseded, approved],
    )

    assert result.answer == approved.quote
    assert [claim.chunk_ids for claim in result.claims] == [[118]]


def test_mock_arabic_superseded_question_prefers_superseded_passage() -> None:
    unrelated_superseded = _evidence(
        7,
        quote=(
            "Synthetic record 7. Status is superseded. Partner is Partner Alpha. "
            "This fixture describes filing requirements."
        ),
    )
    unrelated_superseded.status = "superseded"
    superseded = _evidence(
        119,
        quote="Synthetic contradiction: procurement approval was superseded.",
    )
    superseded.status = "superseded"
    approved = _evidence(
        1,
        quote=(
            "The latest approved procurement procedure requires supplier "
            "verification."
        ),
    )
    approved.status = "approved"

    result = MockAnswerGenerationAdapter().compose(
        task="search",
        question="ما السجل الذي يذكر أن اعتماد المشتريات استُبدل؟",
        locale="ar",
        evidence=[unrelated_superseded, approved, superseded],
    )

    assert [claim.chunk_ids for claim in result.claims] == [[119]]


def test_mock_filing_suggestion_uses_fields_from_guide_evidence() -> None:
    report = FilingReport(
        document_id="R1",
        title="Synthetic training report",
        kind="report",
        evidence=[_evidence(1)],
    )
    guide = _evidence(
        42,
        quote=(
            "Reports belong in /Demo/Training/Reports. Use category Training, "
            "department Programs, and tag training-report."
        ),
    )

    result = MockAnswerGenerationAdapter().suggest(report, [guide])

    assert result is not None
    assert result.category == "Training"
    assert result.department == "Programs"
    assert result.folder == "/Demo/Training/Reports"
    assert result.tags == ["training-report"]
    assert result.guide_evidence_id == guide.chunk_id


@pytest.mark.parametrize(
    "state",
    ["answered", "needs_clarification", "insufficient", "conflict", "review"],
)
def test_answer_result_accepts_contract_states(state: str) -> None:
    result = AnswerGenerationResult.model_validate(
        {
            "answer": "Result",
            "state": state,
            "claims": [],
            "warnings": [],
        }
    )

    assert result.state == state


@pytest.mark.parametrize(
    "payload",
    [
        {
            "answer": "Result",
            "state": "unknown",
            "claims": [],
            "warnings": [],
        },
        {
            "answer": "Result",
            "state": "answered",
            "claims": [{"text": "Claim without evidence IDs"}],
            "warnings": [],
        },
        {
            "answer": "Result",
            "state": "answered",
            "claims": [],
            "warnings": [],
            "uncontracted": True,
        },
    ],
)
def test_answer_result_rejects_malformed_output(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        AnswerGenerationResult.model_validate(payload)


def test_evidence_rejects_unpermitted_metadata() -> None:
    with pytest.raises(ValidationError):
        AnswerEvidence.model_validate(
            {
                **_evidence(14).model_dump(),
                "metadata": {"role_acl": ["reviewer"]},
            }
        )
