from datetime import date

import pytest
from pydantic import ValidationError

from app.ai import AnswerGenerationAdapter, MockAnswerGenerationAdapter
from app.ai.answer import (
    AnswerEvidence,
    AnswerClaim,
    AnswerGenerationResult,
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


def test_mock_conflict_does_not_substitute_an_unrelated_version_pair() -> None:
    previous = _evidence(
        125,
        quote="Superseded procurement procedure version 2 required supplier checks.",
    ).model_copy(
        update={
            "status": "superseded",
            "metadata": _evidence(125).metadata.model_copy(
                update={"id": "SYN-125", "version": "2"}
            ),
        }
    )
    current = _evidence(
        1,
        quote="Approved procurement procedure version 3 requires budget approval.",
    ).model_copy(
        update={
            "metadata": _evidence(1).metadata.model_copy(
                update={"id": "SYN-001", "version": "3", "supersedes": "SYN-125"}
            ),
        }
    )
    draft = _evidence(
        117,
        quote="Synthetic contradiction: procurement approval is still draft.",
    )
    superseded = _evidence(
        119,
        quote="Synthetic contradiction: procurement approval was superseded.",
    ).model_copy(update={"status": "superseded"})

    result = MockAnswerGenerationAdapter().compose(
        task="search",
        question=(
            "Compare the record stating approval is still pending with the "
            "archived decision that says it was replaced."
        ),
        locale="en",
        evidence=[current, previous, draft, superseded],
    )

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


def test_arabic_partner_question_uses_bilingual_partner_metadata() -> None:
    evidence = _evidence(121, quote="Partner Delta signed the service agreement.").model_copy(
        update={"metadata": _evidence(121).metadata.model_copy(update={"partner": "Partner Delta"})}
    )
    second = _evidence(122, quote="Partner Delta confirmed the schedule.").model_copy(
        update={"metadata": _evidence(122).metadata.model_copy(update={"partner": "Partner Delta"})}
    )
    result = MockAnswerGenerationAdapter().compose(
        task="agreements", question="ماذا اتفقنا مع الشريك دلتا؟", locale="ar",
        evidence=[evidence, second],
    )
    assert result.state == "answered"
    assert [claim.chunk_ids for claim in result.claims] == [[121], [122]]


def test_version_comparison_uses_linked_current_and_previous_versions() -> None:
    old = _evidence(125, quote="Superseded procedure version 2 required supplier checks.").model_copy(
        update={"status": "superseded", "metadata": _evidence(125).metadata.model_copy(update={"id": "SYN-125", "version": "2"})}
    )
    current = _evidence(1, quote="Approved procedure version 3 requires budget approval.").model_copy(
        update={"metadata": _evidence(1).metadata.model_copy(update={"id": "SYN-001", "version": "3", "supersedes": "SYN-125"})}
    )
    result = MockAnswerGenerationAdapter().compose(
        task="search", question="Compare the current procedure with the previous version.",
        locale="en", evidence=[old, current],
    )
    assert result.state == "answered"
    assert [claim.chunk_ids for claim in result.claims] == [[1], [125]]


def _linked_versions() -> tuple[AnswerEvidence, AnswerEvidence]:
    previous = _evidence(
        31,
        quote="The earlier procedure lists supplier identity checks.",
    ).model_copy(
        update={
            "status": "superseded",
            "metadata": _evidence(31).metadata.model_copy(
                update={"id": "prior-record", "version": "2"}
            ),
        }
    )
    current = _evidence(
        32,
        quote="The approved procedure requires documented budget approval.",
    ).model_copy(
        update={
            "metadata": _evidence(32).metadata.model_copy(
                update={
                    "id": "current-record",
                    "version": "3",
                    "supersedes": "prior-record",
                }
            ),
        }
    )
    return current, previous


def test_explicit_version_question_selects_only_the_requested_version() -> None:
    current, previous = _linked_versions()

    result = MockAnswerGenerationAdapter().compose(
        task="search",
        question="ما المتطلب الوارد في إجراء المشتريات السابق، الإصدار الثاني؟",
        locale="ar",
        evidence=[current, previous],
    )

    assert result.state == "answered"
    assert [claim.chunk_ids for claim in result.claims] == [[previous.chunk_id]]


def test_replacement_question_selects_the_current_linked_version() -> None:
    current, previous = _linked_versions()

    result = MockAnswerGenerationAdapter().compose(
        task="search",
        question="Which version replaced the earlier procedure?",
        locale="en",
        evidence=[previous, current],
    )

    assert result.state == "answered"
    assert [claim.chunk_ids for claim in result.claims] == [[current.chunk_id]]


def test_explicit_unavailable_version_abstains_instead_of_citing_another() -> None:
    current, _previous = _linked_versions()

    result = MockAnswerGenerationAdapter().compose(
        task="search",
        question="What does version 8 require?",
        locale="en",
        evidence=[current],
    )

    assert result.state == "insufficient"
    assert result.claims == []


@pytest.mark.parametrize(
    ("question", "locale"),
    [
        ("Where should this training report be filed?", "en"),
        ("ما الإدارة والمالك المذكوران لتقارير التدريب؟", "ar"),
    ],
)
def test_filing_intent_prioritizes_guide_over_report(
    question: str,
    locale: str,
) -> None:
    report = _evidence(3, quote="The training report lists attendee totals.")
    guide = _evidence(118, quote="Training reports belong in /Demo/Training/Reports.").model_copy(
        update={"metadata": _evidence(118).metadata.model_copy(update={"kind": "guide", "title": "Filing classification guide"})}
    )
    result = MockAnswerGenerationAdapter().compose(
        task="search", question=question, locale=locale,
        evidence=[report, guide],
    )
    assert result.claims[0].chunk_ids == [118]


def test_arabic_extract_result_formats_each_date_with_one_digit_style() -> None:
    from app.services.answer_orchestration import AnswerOrchestrationService

    result = AnswerGenerationResult(
        answer="Due 2027-02-15.", state="answered",
        claims=[AnswerClaim(text="Due 2027-02-15.", chunk_ids=[4])], warnings=[],
        answer_adapter="extractive",
    )
    formatted = AnswerOrchestrationService._format_arabic_answer_dates(result)
    assert formatted.answer == "Due ٢٠٢٧-٠٢-١٥."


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
            "department Programs, owner Training lead, and tags "
            "quarterly-report, training-report."
        ),
    )

    result = MockAnswerGenerationAdapter().suggest(report, [guide])

    assert result is not None
    assert result.category == "Training"
    assert result.department == "Programs"
    assert result.owner == "Training lead"
    assert result.folder == "/Demo/Training/Reports"
    assert result.tags == ["quarterly-report", "training-report"]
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
