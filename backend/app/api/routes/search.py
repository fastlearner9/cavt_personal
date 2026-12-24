from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.ai.search import AIQueryEmbeddingAdapter
from app.auth import get_current_user
from app.database import get_db
from app.models import User
from app.schemas import (
    DocumentSearchRequest,
    DocumentSearchResponse,
    DocumentSearchResultResponse,
)
from app.services.document_search import (
    DocumentSearchService,
    InvalidQueryEmbeddingError,
)


router = APIRouter(prefix="/search", tags=["search"])


def get_query_embedding_adapter() -> AIQueryEmbeddingAdapter:
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Search is temporarily unavailable.",
    )


def get_document_search_service(
    embedding_adapter: AIQueryEmbeddingAdapter = Depends(
        get_query_embedding_adapter
    ),
    db: Session = Depends(get_db),
) -> DocumentSearchService:
    return DocumentSearchService(db, embedding_adapter)


@router.post("", response_model=DocumentSearchResponse)
def search_documents(
    request: DocumentSearchRequest,
    current_user: User = Depends(get_current_user),
    search_service: DocumentSearchService = Depends(get_document_search_service),
) -> DocumentSearchResponse:
    offset = (request.page_number - 1) * request.page_size
    try:
        results = search_service.search(
            request.query,
            user_id=current_user.id,
            limit=request.page_size,
            offset=offset,
        )
    except InvalidQueryEmbeddingError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The query embedding could not be generated.",
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Search is temporarily unavailable.",
        ) from None
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The search request is invalid.",
        ) from None

    return DocumentSearchResponse(
        results=[
            DocumentSearchResultResponse(
                chunk_id=result.chunk_id,
                document_id=result.document_id,
                page_number=result.page_number,
                citation_text=result.text,
                relevance_score=result.relevance_score,
            )
            for result in results
        ],
        page_number=request.page_number,
        page_size=request.page_size,
    )
