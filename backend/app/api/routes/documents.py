import hashlib
import tempfile
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi import File, Form, UploadFile
from pydantic import ValidationError
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.ai.mock import MockAIIngestionAdapter
from app.ai.local_ingestion import LocalFixtureIngestionAdapter
from app.config import settings
from app.auth import (
    document_access_condition,
    get_current_user,
    require_document_access,
    require_roles,
)
from app.database import get_db, get_session_factory
from app.models import Document, User
from app.schemas import (
    DocumentIngestionRequest,
    DocumentIngestionResponse,
    DocumentVersionResponse,
)
from app.services.fixtures import FixtureResolutionError
from app.services.ingestion import (
    DocumentIngestionService,
    DocumentIngestionServiceError,
)
from app.services.ingestion_persistence import (
    DocumentIngestionDatabaseError,
    DocumentIngestionPersistenceError,
    DuplicateDocumentIdentityError,
    FailedIngestionResultError,
    PartialIngestionConflictError,
    DocumentIngestionPersistenceService,
)


router = APIRouter(prefix="/documents", tags=["documents"])


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str


def get_document_ingestion_service() -> DocumentIngestionService:
    try:
        persistence_service = DocumentIngestionPersistenceService(
            get_session_factory()
        )
    except (RuntimeError, ValueError, SQLAlchemyError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document ingestion is temporarily unavailable.",
        ) from None
    adapter = (
        LocalFixtureIngestionAdapter(
            ocr_provider=(
                settings.ocr_provider
                if settings.external_processing_allowed
                else "tesseract"
            ),
            azure_endpoint=settings.azure_document_intelligence_endpoint,
            azure_key=(
                settings.azure_document_intelligence_key.get_secret_value()
                if settings.azure_document_intelligence_key is not None
                else None
            ),
        )
        if settings.ingestion_mode.casefold() == "local"
        else MockAIIngestionAdapter()
    )
    return DocumentIngestionService(
        adapter=adapter,
        persistence_service=persistence_service,
    )


def get_local_upload_ingestion_service() -> DocumentIngestionService:
    try:
        persistence_service = DocumentIngestionPersistenceService(
            get_session_factory()
        )
    except (RuntimeError, ValueError, SQLAlchemyError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document ingestion is temporarily unavailable.",
        ) from None
    return DocumentIngestionService(
        adapter=LocalFixtureIngestionAdapter(
            ocr_provider=(
                settings.ocr_provider
                if settings.external_processing_allowed
                else "tesseract"
            ),
            azure_endpoint=settings.azure_document_intelligence_endpoint,
            azure_key=(
                settings.azure_document_intelligence_key.get_secret_value()
                if settings.azure_document_intelligence_key is not None
                else None
            ),
        ),
        persistence_service=persistence_service,
    )


def _ingestion_http_error(error: DocumentIngestionServiceError) -> HTTPException:
    cause = error.__cause__
    if isinstance(cause, FixtureResolutionError):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The requested fixture could not be resolved.",
        )
    if isinstance(cause, (DuplicateDocumentIdentityError, PartialIngestionConflictError)):
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The document identity conflicts with existing content.",
        )
    if isinstance(cause, FailedIngestionResultError):
        return HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Document ingestion failed.",
        )
    if isinstance(cause, DocumentIngestionDatabaseError):
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document ingestion is temporarily unavailable.",
        )
    if isinstance(cause, DocumentIngestionPersistenceError):
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The ingestion result could not be accepted.",
        )
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="Document ingestion failed.",
    )


@router.post(
    "/ingest",
    response_model=DocumentIngestionResponse,
)
def ingest_document(
    request: DocumentIngestionRequest,
    current_user: User = Depends(require_roles("staff")),
    ingestion_service: DocumentIngestionService = Depends(
        get_document_ingestion_service
    ),
) -> DocumentIngestionResponse:
    try:
        return ingestion_service.ingest(
            request,
            owner_id=current_user.id,
            actor_id=current_user.id,
        )
    except DocumentIngestionServiceError as exc:
        raise _ingestion_http_error(exc) from None
    except ValidationError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The ingestion request is invalid.",
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document ingestion is temporarily unavailable.",
        ) from None


@router.post(
    "/upload",
    response_model=DocumentIngestionResponse,
)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(..., min_length=1, max_length=512),
    document_type: str = Form(..., min_length=1, max_length=100),
    language: str = Form(..., min_length=2, max_length=35),
    source: str = Form(...),
    reference: str | None = Form(default=None, max_length=255),
    family: str | None = Form(default=None, max_length=255),
    status_value: str = Form(default="unknown", alias="status", max_length=50),
    version: str = Form(default="1", min_length=1, max_length=100),
    current_user: User = Depends(require_roles("staff")),
    ingestion_service: DocumentIngestionService = Depends(
        get_local_upload_ingestion_service
    ),
) -> DocumentIngestionResponse:
    max_bytes = 25 * 1024 * 1024
    suffix = Path(file.filename or "").suffix.casefold()
    if suffix not in {".pdf", ".docx"}:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Upload a PDF or DOCX document.",
        )
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="The uploaded document exceeds the 25 MiB limit.",
        )
    if not content:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The uploaded document is empty.",
        )

    record_id = f"UPLOAD-{uuid4().hex}"
    try:
        request = DocumentIngestionRequest(
            id=record_id,
            version=version,
            title=title,
            document_type=document_type,
            source=source,
            file_ref="uploaded-file",
            reference=reference or record_id,
            family=family,
            language=language,
            status=status_value,
            content_hash=hashlib.sha256(content).hexdigest(),
        )
    except ValidationError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The uploaded document metadata is invalid.",
        ) from None

    try:
        with tempfile.TemporaryDirectory(prefix="cavt-upload-") as directory:
            path = Path(directory) / f"source{suffix}"
            path.write_bytes(content)
            return ingestion_service.ingest_path(
                request,
                path,
                owner_id=current_user.id,
                actor_id=current_user.id,
            )
    except DocumentIngestionServiceError as exc:
        raise _ingestion_http_error(exc) from None
    except (OSError, SQLAlchemyError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document ingestion is temporarily unavailable.",
        ) from None


@router.get("", response_model=list[DocumentResponse])
def list_documents(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[DocumentResponse]:
    statement = (
        select(Document.id, Document.title)
        .where(
            document_access_condition(current_user.id, "read"),
        )
        .order_by(Document.id)
    )
    rows = db.execute(statement).all()
    return [DocumentResponse(id=row.id, title=row.title) for row in rows]


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(
    document: Document = Depends(require_document_access("read")),
) -> Document:
    return document


@router.get(
    "/{document_id}/versions",
    response_model=list[DocumentVersionResponse],
)
def list_document_versions(
    document: Document = Depends(require_document_access("read")),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[DocumentVersionResponse]:
    versions = db.scalars(
        select(Document)
        .where(
            Document.logical_document_id == document.logical_document_id,
            document_access_condition(current_user.id, "read"),
        )
        .order_by(Document.id)
    )
    return [
        DocumentVersionResponse(
            document_id=version.id,
            source_record_id=version.source_record_id,
            version=version.version,
            title=version.title,
            status=version.status,
            date=version.date,
        )
        for version in versions
    ]
