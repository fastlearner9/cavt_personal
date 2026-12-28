from collections.abc import Callable

from fastapi import Depends
from sqlalchemy.orm import Session

from app.ai import AnswerGenerationAdapter, MockAnswerGenerationAdapter
from app.ai.answer_reranker import CrossEncoderAnswerReranker
from app.ai.answer_fallback import FallbackAnswerGenerationAdapter
from app.ai.answer_gemini import GeminiAnswerGenerationAdapter
from app.ai.answer_llm import (
    OllamaAnswerAdapter,
    OpenAiCompatibleAnswerAdapter,
)
from app.api.routes.search import get_query_embedding_adapter
from app.config import settings
from app.database import get_db
from app.services.answer_orchestration import AnswerOrchestrationService
from app.services.filing_workflow import FilingWorkflowService
from app.services.document_search import DocumentSearchService, SearchService
from app.services.local_demo_search import LocalDemoSearchService


def get_answer_generation_adapter() -> AnswerGenerationAdapter:
    provider = settings.llm_provider.casefold()
    if provider == "ollama":
        return FallbackAnswerGenerationAdapter(
            OllamaAnswerAdapter(
                model=settings.ollama_model,
                api_base=settings.ollama_api_base,
            )
        )
    if provider == "openai_compatible":
        if (
            settings.openai_compatible_api_base
            and settings.openai_compatible_api_key is not None
            and settings.openai_compatible_api_key.get_secret_value().strip()
        ):
            return FallbackAnswerGenerationAdapter(
                OpenAiCompatibleAnswerAdapter(
                    api_base=settings.openai_compatible_api_base,
                    api_key=settings.openai_compatible_api_key.get_secret_value(),
                    model=settings.openai_compatible_model,
                )
            )
        return MockAnswerGenerationAdapter()
    if (
        settings.effective_gemini_enabled
        and settings.answer_mode.casefold() == "gemini"
        and not settings.demo_mode
        and settings.gemini_api_key is not None
        and settings.gemini_api_key.get_secret_value().strip()
    ):
        return FallbackAnswerGenerationAdapter(
            GeminiAnswerGenerationAdapter(
                api_key=settings.gemini_api_key.get_secret_value(),
                model=settings.gemini_model,
                requests_per_minute=settings.gemini_requests_per_minute,
            )
        )
    return MockAnswerGenerationAdapter()


def get_document_search_service_factory(
    db: Session = Depends(get_db),
) -> Callable[[], SearchService]:
    if settings.demo_mode:
        return lambda: LocalDemoSearchService(db)
    return lambda: DocumentSearchService(db, get_query_embedding_adapter())


def get_answer_orchestration_service(
    db: Session = Depends(get_db),
    search_service_factory: Callable[[], SearchService] = Depends(
        get_document_search_service_factory
    ),
    answer_adapter: AnswerGenerationAdapter = Depends(
        get_answer_generation_adapter
    ),
) -> AnswerOrchestrationService:
    reranker = (
        CrossEncoderAnswerReranker()
        if db.bind is not None and db.bind.dialect.name == "postgresql"
        else None
    )
    return AnswerOrchestrationService(
        db,
        search_service_factory,
        answer_adapter,
        answer_reranker=reranker,
    )


def get_filing_workflow_service(
    db: Session = Depends(get_db),
    answer_adapter: AnswerGenerationAdapter = Depends(
        get_answer_generation_adapter
    ),
) -> FilingWorkflowService:
    return FilingWorkflowService(db, answer_adapter)
