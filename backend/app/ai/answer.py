from datetime import date as Date
from typing import Annotated, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr

from app.schemas import (
    AnswerLocale,
    AnswerState,
    AnswerTask,
    DocumentSource,
    FilingFields,
)

PositiveStrictInt = Annotated[StrictInt, Field(gt=0)]


class AnswerGenerationError(RuntimeError):
    """Raised when an answer-generation adapter cannot satisfy a request."""


class AnswerEvidenceMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    version: str | None = None
    source: DocumentSource | None = None
    reference: str | None = None
    family: str | None = None
    title: str | None = None
    language: str | None = None
    kind: str | None = None
    links: list[str] | None = None
    due_date: Date | None = None
    closed_by: str | None = None
    partner: str | None = None
    guide_rule: str | None = None
    supersedes: str | None = None


class AnswerEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: PositiveStrictInt
    document_id: StrictInt | StrictStr
    page: PositiveStrictInt
    quote: str
    reranker_score: float | None = None
    weak_ocr: bool
    date: Date | None = None
    status: str | None = None
    metadata: AnswerEvidenceMetadata | None = None


class FilingReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: StrictInt | StrictStr
    title: str
    reference: str | None = None
    source: DocumentSource | None = None
    family: str | None = None
    language: str | None = None
    status: str | None = None
    date: Date | None = None
    kind: str | None = None
    department: str | None = None
    evidence: list[AnswerEvidence]


class FilingSuggestion(FilingFields):
    guide_evidence_id: PositiveStrictInt


class AnswerClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    chunk_ids: list[PositiveStrictInt] = Field(min_length=1)


class AnswerGenerationWarning(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1)
    chunk_ids: list[PositiveStrictInt]
    message: str = Field(min_length=1)


class AnswerGenerationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str
    state: AnswerState
    claims: list[AnswerClaim]
    warnings: list[AnswerGenerationWarning]
    answer_adapter: str | None = None
    answer_model: str | None = None
    fallback_reason: str | None = None


@runtime_checkable
class AnswerGenerationAdapter(Protocol):
    """Backend-facing contract for grounded answer composition."""

    def compose(
        self,
        task: AnswerTask,
        question: str,
        locale: AnswerLocale,
        evidence: list[AnswerEvidence],
    ) -> AnswerGenerationResult:
        """Compose a structured answer using only the supplied evidence.

        Implementations may raise AnswerGenerationError when generation fails.
        """
        ...

    def suggest(
        self,
        report: FilingReport,
        guide_rules: list[AnswerEvidence],
    ) -> FilingSuggestion | None:
        """Suggest filing fields grounded in one of the supplied guide rules.

        Implementations may raise AnswerGenerationError when suggestion fails.
        """
        ...
