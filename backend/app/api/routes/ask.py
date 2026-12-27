from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError

from app.ai import AnswerGenerationError
from app.ai.query_translation import GeminiQueryTranslationRateLimited
from app.api.dependencies import (
    get_answer_orchestration_service,
    get_filing_workflow_service,
)
from app.auth import get_current_user
from app.models import User
from app.schemas import AskRequest, AskResponse
from app.services.answer_orchestration import (
    AnswerOrchestrationService,
    InvalidAnswerGenerationOutput,
)
from app.services.document_search import (
    InvalidQueryEmbeddingError,
)
from app.services.filing_workflow import (
    FilingResourceNotFound,
    FilingTransitionConflict,
    FilingWorkflowService,
    InvalidFilingSuggestion,
)
from app.services.ask_rate_limit import ask_rate_limiter


router = APIRouter(prefix="/ask", tags=["ask"])


@router.post("", response_model=AskResponse)
def ask(
    request: AskRequest,
    current_user: User = Depends(get_current_user),
    answer_service: AnswerOrchestrationService = Depends(
        get_answer_orchestration_service
    ),
    filing_service: FilingWorkflowService = Depends(
        get_filing_workflow_service
    ),
) -> AskResponse:
    retry_after = ask_rate_limiter.check(current_user.id)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many ask requests. Please try again shortly.",
            headers={"Retry-After": str(retry_after)},
        )
    try:
        if request.task == "filing":
            if not any(role.name == "staff" for role in current_user.roles):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Insufficient permissions",
                )
            return filing_service.create_preview(
                request,
                proposer_id=current_user.id,
            )
        return answer_service.ask(request, user_id=current_user.id)
    except InvalidQueryEmbeddingError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The search embedding could not be generated.",
        ) from None
    except InvalidAnswerGenerationOutput:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The answer generator returned an invalid result.",
        ) from None
    except InvalidFilingSuggestion:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The filing suggestion was invalid.",
        ) from None
    except FilingResourceNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not Found",
        ) from None
    except FilingTransitionConflict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The filing preview is no longer available.",
        ) from None
    except AnswerGenerationError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Answer generation failed.",
        ) from None
    except GeminiQueryTranslationRateLimited:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Gemini rate limited query translation; stop and retry later.",
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Answer service is temporarily unavailable.",
        ) from None
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The ask request is invalid.",
        ) from None
