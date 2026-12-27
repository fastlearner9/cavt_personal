from datetime import date as Date, datetime
from typing import Annotated, Any, Literal

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    NonNegativeInt,
    PositiveInt,
    StrictInt,
    StrictStr,
    field_validator,
    model_validator,
)


DocumentSource = Literal["diwan", "shared"]
IngestionStatus = Literal["success", "partial", "failed"]
AnswerTask = Literal["search", "agreements", "followups", "filing"]
AnswerLocale = Literal["ar", "en"]
AnswerState = Literal[
    "answered",
    "needs_clarification",
    "insufficient",
    "conflict",
    "review",
]
LocalFileReference = Annotated[
    str,
    Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"),
]
EmbeddingVector = Annotated[
    list[FiniteFloat],
    Field(min_length=384, max_length=384),
]


class DocumentPageIngestion(BaseModel):
    page_number: int = Field(gt=0)
    original_text: str
    weak_ocr: bool
    ocr_confidence: FiniteFloat | None = Field(default=None, ge=0, le=1)
    ocr_provider: str | None = Field(default=None, max_length=40)


class DocumentChunkIngestion(BaseModel):
    chunk_id: str = Field(min_length=1)
    page_number: int = Field(gt=0)
    locator: str | None = Field(default=None, max_length=1024)
    original_text: str
    normalized_text: str
    embedding: EmbeddingVector
    embedding_model: str = Field(min_length=1)
    weak_ocr: bool


class DocumentMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=255)
    version: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=512)
    document_type: str = Field(
        min_length=1,
        max_length=100,
        validation_alias=AliasChoices("document_type", "kind"),
    )
    reference: str | None = None
    family: str | None = None
    language: str | None = None
    department: str | None = None
    status: str | None = None
    date: Date | None = None
    supersedes: str | None = None
    due_date: Date | None = None
    reply_id: str | None = Field(default=None, max_length=255)
    reply_required: bool = False
    closed_by: str | None = Field(default=None, max_length=255)
    partner: str | None = None
    content_hash: str | None = None


class DocumentIngestionRequest(DocumentMetadata):
    source: DocumentSource
    file_ref: LocalFileReference = Field(
        description="Opaque backend-issued reference, not a filesystem path.",
    )


class IngestionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: IngestionStatus
    pages: list[DocumentPageIngestion]
    chunks: list[DocumentChunkIngestion]
    warnings: list[Any]


class DocumentIngestionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: int = Field(gt=0)
    status: IngestionStatus
    page_count: int = Field(ge=0)
    chunk_count: int = Field(ge=0)
    warnings: list[Any]


class DocumentSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=2000)
    page_number: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)

    @field_validator("query")
    @classmethod
    def strip_query(cls, query: str) -> str:
        normalized_query = query.strip()
        if not normalized_query:
            raise ValueError("Search query must not be empty.")
        return normalized_query


class DocumentSearchResultResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: int = Field(gt=0)
    document_id: int = Field(gt=0)
    page_number: int = Field(gt=0)
    citation_text: str
    relevance_score: FiniteFloat


class DocumentSearchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: list[DocumentSearchResultResponse]
    page_number: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)


class DocumentChunkResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: PositiveInt
    document_id: PositiveInt
    page_number: PositiveInt
    text: str


class DocumentVersionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: PositiveInt
    source_record_id: str | None = None
    version: str
    title: str
    status: str | None
    date: Date | None


class AskCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    document_id: StrictInt | StrictStr
    reference: str | None
    page: PositiveInt
    title: str
    source: DocumentSource | None
    status: str | None
    date: Date | None = None
    language: str | None = None
    version: str | None = None
    quote: str
    previous_versions: list[DocumentVersionResponse] = Field(default_factory=list)


class FollowUpResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: PositiveInt
    reference: str | None
    title: str
    due_date: Date | None
    status: str | None
    uncertain: bool
    evidence: AskCitation | None


class AuditEventResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: PositiveInt
    action: str
    resource_type: str
    resource_id: PositiveInt
    actor_username: str | None
    created_at: datetime
    details: dict[str, Any]


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task: AnswerTask
    question: str = Field(min_length=1, max_length=2000)
    locale: AnswerLocale
    document_id: StrictInt | StrictStr | None = None

    @field_validator("question")
    @classmethod
    def strip_question(cls, question: str) -> str:
        normalized_question = question.strip()
        if not normalized_question:
            raise ValueError("Question must not be empty.")
        return normalized_question

    @model_validator(mode="after")
    def require_filing_document(self) -> "AskRequest":
        if self.task == "filing" and self.document_id is None:
            raise ValueError("Filing requests require document_id.")
        return self


class AskWarning(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    citation_ids: list[str]
    message: str


class AskItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: Date | None
    status: str | None
    text: str
    citation_ids: list[str]
    record_id: str | None = None
    due_date: Date | None = None
    followup_state: str | None = None
    uncertain: bool = False


class AskClarificationOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: PositiveInt
    record_id: str | None
    title: str
    status: str | None
    date: Date | None


class AskResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: AnswerState
    answer: str
    elapsed_ms: NonNegativeInt | None
    citations: list[AskCitation]
    warnings: list[AskWarning]
    items: list[AskItem]
    preview: dict[str, Any] | None
    answer_adapter: str | None = None
    answer_model: str | None = None
    fallback_reason: str | None = None
    clarification_options: list[AskClarificationOption] = Field(default_factory=list)


class FilingFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(min_length=1, max_length=150)
    department: str | None = Field(default=None, max_length=150)
    owner: str | None = Field(default=None, max_length=255)
    folder: str = Field(min_length=1, max_length=1024)
    tags: list[str] = Field(max_length=50)

    @field_validator("category", "department", "owner", "folder")
    @classmethod
    def strip_text_fields(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Text fields must not be empty.")
        return normalized

    @field_validator("folder")
    @classmethod
    def validate_folder(cls, folder: str) -> str:
        if (
            not folder.startswith("/")
            or "\\" in folder
            or "\x00" in folder
            or any(part in {".", ".."} for part in folder.split("/")[1:])
        ):
            raise ValueError("Folder must be an absolute normalized path.")
        return folder.rstrip("/") or "/"

    @field_validator("tags")
    @classmethod
    def validate_tags(cls, tags: list[str]) -> list[str]:
        normalized_tags = [tag.strip() for tag in tags]
        if any(not tag or len(tag) > 100 for tag in normalized_tags):
            raise ValueError("Tags must be non-empty and at most 100 characters.")
        if len({tag.casefold() for tag in normalized_tags}) != len(normalized_tags):
            raise ValueError("Tags must be unique.")
        return normalized_tags


class FilingPreviewUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: PositiveInt
    category: str | None = Field(default=None, max_length=150)
    department: str | None = Field(default=None, max_length=150)
    owner: str | None = Field(default=None, max_length=255)
    folder: str | None = Field(default=None, max_length=1024)
    tags: list[str] | None = Field(default=None, max_length=50)

    @model_validator(mode="after")
    def require_an_edit(self) -> "FilingPreviewUpdateRequest":
        if not self.model_fields_set.difference({"revision"}):
            raise ValueError("At least one filing field must be updated.")
        return self


class FilingPreviewConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: PositiveInt
    confirmed: Literal[True]


class FilingPreviewRejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: PositiveInt
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, reason: str) -> str:
        normalized = reason.strip()
        if not normalized:
            raise ValueError("Rejection reason must not be empty.")
        return normalized


class FilingPreviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: PositiveInt
    revision: PositiveInt
    state: Literal["pending", "confirmed", "rejected", "withdrawn", "expired"]
    document_id: StrictInt | StrictStr
    reviewer_id: PositiveInt
    category: str | None
    department: str | None
    owner: str | None
    folder: str | None
    tags: list[str]
    expires_at: datetime
    guide_citation_id: str | None
    rejection_reason: str | None


class FilingPreviewDetailResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preview: FilingPreviewResponse
    citations: list[AskCitation]


class FilingPreviewConfirmResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: PositiveInt
    revision: PositiveInt
    state: Literal["confirmed"]
    simulated: Literal[True]
