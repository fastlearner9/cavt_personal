from collections.abc import Sequence


class MultilingualE5QueryEmbeddingAdapter:
    """Lazy local multilingual-e5-small query embedding adapter."""

    model_name = "intfloat/multilingual-e5-small"
    dimension = 384

    def __init__(self) -> None:
        self._model = None

    def _load(self):
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                raise RuntimeError(
                    "sentence-transformers is not installed."
                ) from exc
            self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed_query(self, query: str) -> Sequence[float]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Query must not be empty.")
        model = self._load()
        embedding = model.encode(
            f"query: {query.strip()}",
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        values = embedding.tolist()
        if len(values) != self.dimension:
            raise ValueError("The embedding adapter returned the wrong dimension.")
        return values
