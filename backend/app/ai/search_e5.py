from collections.abc import Sequence


class MultilingualE5QueryEmbeddingAdapter:
    """Lazy offline multilingual-e5-small ONNX query embedding adapter."""

    model_name = "intfloat/multilingual-e5-small"
    dimension = 384
    _shared_session = None
    _shared_tokenizer = None

    def __init__(self) -> None:
        self._session = None
        self._tokenizer = None

    def _load(self):
        if self._shared_session is None:
            try:
                from transformers import AutoTokenizer
                import onnxruntime as ort
                from huggingface_hub import snapshot_download
            except ImportError as exc:
                raise RuntimeError("ONNX embedding dependencies are not installed.") from exc
            model_dir = snapshot_download(
                repo_id=self.model_name,
                allow_patterns=["onnx/*", "tokenizer.json", "tokenizer_config.json", "sentencepiece.bpe.model", "special_tokens_map.json", "config.json"],
            )
            import os
            onnx_path = os.path.join(model_dir, "onnx", "model_qint8_avx512_vnni.onnx")
            if not os.path.exists(onnx_path):
                onnx_path = os.path.join(model_dir, "onnx", "model_O4.onnx")
            self.__class__._shared_tokenizer = AutoTokenizer.from_pretrained(model_dir)
            self.__class__._shared_session = ort.InferenceSession(
                onnx_path,
                providers=["CPUExecutionProvider"],
            )
        self._tokenizer = self._shared_tokenizer
        self._session = self._shared_session
        return self

    def embed_query(self, query: str) -> Sequence[float]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Query must not be empty.")
        return self._encode([f"query: {query.strip()}"])[0]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        if not texts or any(not isinstance(text, str) or not text.strip() for text in texts):
            raise ValueError("Passages must be non-empty strings.")
        return self._encode([f"passage: {text.strip()}" for text in texts])

    def _encode(self, prefixed_texts: list[str]) -> list[list[float]]:
        self._load()
        encoded = self._tokenizer(
            prefixed_texts,
            max_length=512,
            padding=True,
            truncation=True,
            return_tensors="np",
        )
        import numpy as np
        feeds = {}
        for name in [item.name for item in self._session.get_inputs()]:
            if name in encoded:
                feeds[name] = encoded[name]
            elif name == "token_type_ids":
                feeds[name] = encoded["input_ids"] * 0
        output = self._session.run(None, feeds)[0]
        mask = encoded["attention_mask"][..., None]
        pooled = (output * mask).sum(axis=1) / mask.sum(axis=1)
        pooled = pooled / np.maximum(
            np.linalg.norm(pooled, axis=1, keepdims=True),
            1e-12,
        )
        values = pooled.tolist()
        if any(len(row) != self.dimension for row in values):
            raise ValueError("The embedding adapter returned the wrong dimension.")
        return values
