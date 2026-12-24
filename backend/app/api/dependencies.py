from collections.abc import Callable

from fastapi import Depends
from sqlalchemy.orm import Session

from app.ai import AnswerGenerationAdapter, MockAnswerGenerationAdapter
from app.api.routes.search import get_query_embedding_adapter
from app.database import get_db
from app.services.answer_orchestration import AnswerOrchestrationService
from app.services.document_search import DocumentSearchService
from app.services.filing_workflow import FilingWorkflowService


def get_answer_generation_adapter() -> AnswerGenerationAdapter:
    return MockAnswerGenerationAdapter()


def get_document_search_service_factory(
    db: Session = Depends(get_db),
) -> Callable[[], DocumentSearchService]:
    return lambda: DocumentSearchService(db, get_query_embedding_adapter())


def get_answer_orchestration_service(
    db: Session = Depends(get_db),
    search_service_factory: Callable[
        [], DocumentSearchService
    ] = Depends(get_document_search_service_factory),
    answer_adapter: AnswerGenerationAdapter = Depends(
        get_answer_generation_adapter
    ),
) -> AnswerOrchestrationService:
    return AnswerOrchestrationService(db, search_service_factory, answer_adapter)


def get_filing_workflow_service(
    db: Session = Depends(get_db),
    answer_adapter: AnswerGenerationAdapter = Depends(
        get_answer_generation_adapter
    ),
) -> FilingWorkflowService:
    return FilingWorkflowService(db, answer_adapter)
