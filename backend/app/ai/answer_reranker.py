import re
from threading import Lock

import numpy as np

from app.ai.answer import AnswerEvidence, AnswerGenerationError
from app.text_normalization import arabic_reranker_aliases


RERANKER_MODEL = "Horizon-Labs/multilingual-reranker-small"
RERANKER_REVISION = "71cee4be46041e0d204350b57189e5903fe735e1"
RERANKER_ONNX_FILE = "onnx/model_quantized.onnx"
RERANKER_MIN_SCORE = 0.4
RERANKER_CONFLICT_MIN_SCORE = 0.01
RERANKER_MAX_LENGTH = 384
RERANKER_BATCH_SIZE = 32


class CrossEncoderAnswerReranker:
    """Score authorized answer passages with the pinned offline ONNX model."""

    _shared_session = None
    _shared_tokenizer = None
    _load_lock = Lock()

    def __init__(self) -> None:
        self._session = None
        self._tokenizer = None

    def rerank(
        self,
        question: str,
        evidence: list[AnswerEvidence],
    ) -> tuple[list[AnswerEvidence], float]:
        passages: list[str] = []
        candidates: list[tuple[int, AnswerEvidence, str]] = []
        for index, item in enumerate(evidence):
            title = (
                item.metadata.title
                if item.metadata is not None and item.metadata.title
                else ""
            )
            sentences = self._sentences(item.quote)
            candidate_quotes = (
                [
                    " ".join(sentences[start : start + 2])
                    for start in range(len(sentences) - 1)
                ]
                if len(sentences) > 1
                else sentences
            )
            for quote in candidate_quotes:
                passages.append(f"{title}\n{quote}".strip())
                candidates.append((index, item, quote))
        if not candidates:
            return [], 0.0

        self._load()
        ranking_question = " ".join(
            (question, *arabic_reranker_aliases(question))
        )
        scores: list[float] = []
        for start in range(0, len(passages), RERANKER_BATCH_SIZE):
            batch = passages[start : start + RERANKER_BATCH_SIZE]
            encoded = self._tokenizer(
                [ranking_question] * len(batch),
                batch,
                padding=True,
                truncation=True,
                max_length=RERANKER_MAX_LENGTH,
                return_tensors="np",
            )
            feeds = {}
            for name in (item.name for item in self._session.get_inputs()):
                if name in encoded:
                    feeds[name] = encoded[name]
                elif name == "token_type_ids":
                    feeds[name] = np.zeros_like(encoded["input_ids"])
            logits = np.asarray(self._session.run(None, feeds)[0]).reshape(-1)
            probabilities = 1.0 / (
                1.0 + np.exp(-np.clip(logits, -80.0, 80.0))
            )
            scores.extend(float(score) for score in probabilities)

        best_by_evidence: dict[int, tuple[float, AnswerEvidence]] = {}
        for score, (index, item, sentence) in zip(scores, candidates):
            current = best_by_evidence.get(index)
            if current is None or score > current[0]:
                best_by_evidence[index] = (
                    score,
                    item.model_copy(
                        update={
                            "quote": sentence,
                            "reranker_score": score,
                        }
                    ),
                )

        ranked = sorted(
            best_by_evidence.values(),
            key=lambda result: result[0],
            reverse=True,
        )
        return [item for _, item in ranked], ranked[0][0]

    def warmup(self) -> None:
        self._load()

    def _load(self) -> None:
        if self._shared_session is None:
            with self._load_lock:
                if self._shared_session is None:
                    try:
                        import onnxruntime as ort
                        from huggingface_hub import snapshot_download
                        from transformers import AutoTokenizer

                        model_dir = snapshot_download(
                            repo_id=RERANKER_MODEL,
                            revision=RERANKER_REVISION,
                            allow_patterns=[
                                RERANKER_ONNX_FILE,
                                "config.json",
                                "tokenizer.json",
                                "tokenizer_config.json",
                                "special_tokens_map.json",
                                "vocab.txt",
                                "sentencepiece.bpe.model",
                                "added_tokens.json",
                            ],
                            local_files_only=True,
                        )
                        options = ort.SessionOptions()
                        options.intra_op_num_threads = 4
                        options.inter_op_num_threads = 1
                        self.__class__._shared_tokenizer = (
                            AutoTokenizer.from_pretrained(
                                model_dir,
                                local_files_only=True,
                            )
                        )
                        self.__class__._shared_session = ort.InferenceSession(
                            f"{model_dir}/{RERANKER_ONNX_FILE}",
                            sess_options=options,
                            providers=["CPUExecutionProvider"],
                        )
                    except (ImportError, OSError, RuntimeError, ValueError) as exc:
                        raise AnswerGenerationError(
                            "The pinned offline answer reranker is unavailable."
                        ) from exc
        self._tokenizer = self._shared_tokenizer
        self._session = self._shared_session

    @staticmethod
    def _sentences(text: str) -> list[str]:
        sentences = [
            part.strip()
            for part in re.findall(
                r".*?(?:[.!?؟。]|$)",
                text,
                flags=re.DOTALL,
            )
            if part.strip()
        ]
        return sentences or [text.strip()]
