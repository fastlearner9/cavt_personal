from pathlib import Path
from typing import Protocol, runtime_checkable

from app.schemas import DocumentMetadata, IngestionResult


class AIIngestionError(RuntimeError):
    """Raised by an AI adapter when pipeline execution fails."""


@runtime_checkable
class AIIngestionAdapter(Protocol):
    """Backend-facing contract for an AI ingestion implementation."""

    def ingest(
        self,
        source: str,
        path: Path,
        metadata: DocumentMetadata,
    ) -> IngestionResult:
        """Raise AIIngestionError when pipeline execution fails."""
        ...
