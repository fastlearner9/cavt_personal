from fastapi import APIRouter, Depends, HTTPException, status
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
        LocalFixtureIngestionAdapter()
        if settings.ingestion_mode.casefold() == "local"
        else MockAIIngestionAdapter()
    )
    return DocumentIngestionService(
        adapter=adapter,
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
            version=version.version,
            title=version.title,
            status=version.status,
            date=version.date,
        )
        for version in versions
    ]
