from types import SimpleNamespace

import numpy as np

from app.ai.answer import AnswerEvidence
from app.ai.answer_reranker import CrossEncoderAnswerReranker


def test_cross_encoder_selects_the_highest_scoring_sentence_without_loading_a_model(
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
            return (np.asarray([[0.0], [3.0]])[feeds["input_ids"][:, 0]],)

    def fake_load():
        reranker._tokenizer = FakeTokenizer()
        reranker._session = FakeSession()

    monkeypatch.setattr(reranker, "_load", fake_load)
    evidence = AnswerEvidence(
        chunk_id=1,
        document_id="SYN-001",
        page=1,
        quote="The first sentence is unrelated. The second sentence answers it.",
        weak_ocr=False,
        metadata={"title": "Synthetic procedure"},
    )

    ranked, score = reranker.rerank("What is the answer?", [evidence])

    assert ranked[0].quote == "The second sentence answers it."
    assert ranked[0].reranker_score == score
    assert score > 0.9
