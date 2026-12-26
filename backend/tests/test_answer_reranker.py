from types import SimpleNamespace

import numpy as np

from app.ai.answer import AnswerEvidence
from app.ai.answer_reranker import CrossEncoderAnswerReranker


def test_cross_encoder_selects_the_highest_scoring_passage_without_loading_a_model(
    monkeypatch,
) -> None:
    reranker = CrossEncoderAnswerReranker()

    class FakeTokenizer:
        def __call__(self, _questions, passages, **_kwargs):
            return {
                "input_ids": np.arange(len(passages), dtype=np.int64)[:, None],
                "attention_mask": np.ones(
                    (len(passages), 1),
                    dtype=np.int64,
                ),
            }

    class FakeSession:
        def get_inputs(self):
            return [SimpleNamespace(name="input_ids")]

        def run(self, _outputs, feeds):
            logits = np.zeros((len(feeds["input_ids"]), 1))
            logits[1, 0] = 3.0
            return (logits,)

    def fake_load():
        reranker._tokenizer = FakeTokenizer()
        reranker._session = FakeSession()

    monkeypatch.setattr(reranker, "_load", fake_load)
    evidence = AnswerEvidence(
        chunk_id=1,
        document_id="SYN-001",
        page=1,
        quote=(
            "The first sentence is unrelated. "
            "The second sentence answers it. "
            "The third sentence adds context."
        ),
        weak_ocr=False,
        metadata={"title": "Synthetic procedure"},
    )

    ranked, score = reranker.rerank("What is the answer?", [evidence])

    assert ranked[0].quote == (
        "The second sentence answers it. The third sentence adds context."
    )
    assert ranked[0].reranker_score == score
    assert score > 0.9


def test_cross_encoder_can_select_adjacent_sentences_as_one_grounded_passage(
    monkeypatch,
) -> None:
    reranker = CrossEncoderAnswerReranker()

    class FakeTokenizer:
        def __call__(self, _questions, passages, **_kwargs):
            return {
                "input_ids": np.arange(len(passages), dtype=np.int64)[:, None],
                "attention_mask": np.ones(
                    (len(passages), 1),
                    dtype=np.int64,
                ),
            }

    class FakeSession:
        def get_inputs(self):
            return [SimpleNamespace(name="input_ids")]

        def run(self, _outputs, feeds):
            logits = np.full((len(feeds["input_ids"]), 1), -5.0)
            logits[0, 0] = 5.0
            return (logits,)

    def fake_load():
        reranker._tokenizer = FakeTokenizer()
        reranker._session = FakeSession()

    monkeypatch.setattr(reranker, "_load", fake_load)
    evidence = AnswerEvidence(
        chunk_id=2,
        document_id="SYN-005",
        page=1,
        quote="Reference 135. Owner is the security team.",
        weak_ocr=False,
        status="approved",
        metadata={"title": "Synthetic visitor access record 5", "kind": "record"},
    )

    ranked, _score = reranker.rerank(
        "Who owns the record with reference 135?",
        [evidence],
    )

    assert ranked[0].quote == "Reference 135. Owner is the security team."


def test_cross_encoder_expands_only_known_arabic_terms_for_reranking(
    monkeypatch,
) -> None:
    reranker = CrossEncoderAnswerReranker()
    captured_questions = []

    class FakeTokenizer:
        def __call__(self, questions, passages, **_kwargs):
            captured_questions.extend(questions)
            return {
                "input_ids": np.zeros((len(passages), 1), dtype=np.int64),
                "attention_mask": np.ones(
                    (len(passages), 1),
                    dtype=np.int64,
                ),
            }

    class FakeSession:
        def get_inputs(self):
            return [SimpleNamespace(name="input_ids")]

        def run(self, _outputs, feeds):
            return (np.zeros((len(feeds["input_ids"]), 1)),)

    def fake_load():
        reranker._tokenizer = FakeTokenizer()
        reranker._session = FakeSession()

    monkeypatch.setattr(reranker, "_load", fake_load)
    evidence = AnswerEvidence(
        chunk_id=3,
        document_id="SYN-121",
        page=1,
        quote="Joint written sign-off is required for changes.",
        weak_ocr=False,
    )

    reranker.rerank(
        "هل تغيير اتفاقية Partner Delta بحاجة لتوقيع الطرفين؟",
        [evidence],
    )

    assert len(captured_questions) == 1
    assert captured_questions[0].startswith(
        "هل تغيير اتفاقية Partner Delta بحاجة لتوقيع الطرفين؟"
    )
    assert {"agreement", "sign-off"} <= set(captured_questions[0].split())
