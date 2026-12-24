import re

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import get_filing_workflow_service
from app.auth import get_current_user, require_roles
from app.models import User
from app.schemas import (
    FilingPreviewConfirmRequest,
    FilingPreviewConfirmResponse,
    FilingPreviewDetailResponse,
    FilingPreviewRejectRequest,
    FilingPreviewResponse,
    FilingPreviewUpdateRequest,
)
from app.services.filing_workflow import (
    FilingResourceNotFound,
    FilingTransitionConflict,
    FilingWorkflowService,
    InvalidFilingPreviewFields,
)


router = APIRouter(prefix="/previews", tags=["previews"])


def _preview_http_error(error: Exception) -> HTTPException:
    if isinstance(error, FilingResourceNotFound):
        return HTTPException(status_code=404, detail="Not Found")
    if isinstance(error, FilingTransitionConflict):
        return HTTPException(
            status_code=409,
            detail="The filing preview is stale, expired, or no longer pending.",
        )
    if isinstance(error, InvalidFilingPreviewFields):
        return HTTPException(
            status_code=422,
            detail="The filing preview fields are invalid.",
        )
    if isinstance(error, SQLAlchemyError):
        return HTTPException(
            status_code=503,
            detail="Filing previews are temporarily unavailable.",
        )
    raise error


def _parse_if_match_revision(value: str | None) -> int:
    if value is None:
        raise HTTPException(
            status_code=status.HTTP_428_PRECONDITION_REQUIRED,
            detail="If-Match revision is required.",
        )
    normalized = value.strip()
    match = re.fullmatch(r'"?([1-9][0-9]*)"?', normalized)
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="If-Match must contain the current revision.",
        )
    return int(match.group(1))


@router.get("", response_model=list[FilingPreviewResponse])
def list_previews(
    state: str = "pending",
    reviewer: User = Depends(require_roles("reviewer")),
    filing_service: FilingWorkflowService = Depends(
        get_filing_workflow_service
    ),
) -> list[FilingPreviewResponse]:
    if state != "pending":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Only pending previews can be listed.",
        )
    try:
        return filing_service.list_pending(reviewer.id)
    except (FilingResourceNotFound, FilingTransitionConflict, SQLAlchemyError) as exc:
        raise _preview_http_error(exc) from None


@router.get("/{preview_id}", response_model=FilingPreviewDetailResponse)
def get_preview(
    preview_id: int,
    current_user: User = Depends(get_current_user),
    filing_service: FilingWorkflowService = Depends(
        get_filing_workflow_service
    ),
) -> FilingPreviewDetailResponse:
    try:
        return filing_service.get_preview(preview_id, user_id=current_user.id)
    except (FilingResourceNotFound, FilingTransitionConflict, SQLAlchemyError) as exc:
        raise _preview_http_error(exc) from None


@router.patch("/{preview_id}", response_model=FilingPreviewDetailResponse)
def edit_preview(
    preview_id: int,
    request: FilingPreviewUpdateRequest,
    reviewer: User = Depends(require_roles("reviewer")),
    filing_service: FilingWorkflowService = Depends(
        get_filing_workflow_service
    ),
) -> FilingPreviewDetailResponse:
    try:
        return filing_service.edit_preview(
            preview_id,
            request,
            reviewer_id=reviewer.id,
        )
    except (
        FilingResourceNotFound,
        FilingTransitionConflict,
        InvalidFilingPreviewFields,
        SQLAlchemyError,
    ) as exc:
        raise _preview_http_error(exc) from None


@router.post(
    "/{preview_id}/confirm",
    response_model=FilingPreviewConfirmResponse,
)
def confirm_preview(
    preview_id: int,
    request: FilingPreviewConfirmRequest,
    reviewer: User = Depends(require_roles("reviewer")),
    filing_service: FilingWorkflowService = Depends(
        get_filing_workflow_service
    ),
) -> FilingPreviewConfirmResponse:
    try:
        return filing_service.confirm_preview(
            preview_id,
            request.revision,
            confirmed=request.confirmed,
            reviewer_id=reviewer.id,
        )
    except (FilingResourceNotFound, FilingTransitionConflict, SQLAlchemyError) as exc:
        raise _preview_http_error(exc) from None


@router.post(
    "/{preview_id}/reject",
    response_model=FilingPreviewDetailResponse,
)
def reject_preview(
    preview_id: int,
    request: FilingPreviewRejectRequest,
    reviewer: User = Depends(require_roles("reviewer")),
    filing_service: FilingWorkflowService = Depends(
        get_filing_workflow_service
    ),
) -> FilingPreviewDetailResponse:
    try:
        return filing_service.reject_preview(
            preview_id,
            request.revision,
            request.reason,
            reviewer_id=reviewer.id,
        )
    except (FilingResourceNotFound, FilingTransitionConflict, SQLAlchemyError) as exc:
        raise _preview_http_error(exc) from None


@router.delete("/{preview_id}", response_model=FilingPreviewDetailResponse)
def withdraw_preview(
    preview_id: int,
    proposer: User = Depends(get_current_user),
    filing_service: FilingWorkflowService = Depends(
        get_filing_workflow_service
    ),
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> FilingPreviewDetailResponse:
    revision = _parse_if_match_revision(if_match)
    try:
        return filing_service.withdraw_preview(
            preview_id,
            revision,
            proposer_id=proposer.id,
        )
    except (FilingResourceNotFound, FilingTransitionConflict, SQLAlchemyError) as exc:
        raise _preview_http_error(exc) from None
