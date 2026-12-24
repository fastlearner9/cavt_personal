from collections.abc import Sequence
from typing import Protocol, runtime_checkable


@runtime_checkable
class AIQueryEmbeddingAdapter(Protocol):
    """Backend-facing contract for generating semantic search embeddings."""

    def embed_query(self, query: str) -> Sequence[float]:
        """Return the canonical 384-dimensional query embedding."""
        ...
