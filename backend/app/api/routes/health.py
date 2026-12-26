from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db


router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def ready(db: Session = Depends(get_db)) -> dict[str, object]:
    try:
        db.execute(text("SELECT 1"))
        database_ready = True
    except Exception:
        database_ready = False

    if settings.demo_mode:
        embedding_ready = True
        retrieval_ready = True
        answer_ready = True
        mode = "synthetic-demo"
    elif (
        settings.cavt_dataset == "imported"
        and not settings.imported_data_external_processing_approved
    ):
        embedding_ready = settings.embedding_mode.casefold() == "e5"
        retrieval_ready = embedding_ready
        answer_ready = True
        mode = "extractive"
    elif settings.embedding_mode.casefold() == "e5":
        embedding_ready = True
        retrieval_ready = True
        answer_ready = settings.answer_mode.casefold() in {"extractive", "gemini"}
        mode = settings.answer_mode
    else:
        embedding_ready = False
        retrieval_ready = False
        answer_ready = settings.answer_mode.casefold() in {"extractive", "gemini"}
        mode = settings.answer_mode

    gemini_configured = bool(
        settings.gemini_api_key is not None
        and settings.gemini_api_key.get_secret_value().strip()
    )
    return {
        "ready": database_ready and embedding_ready and retrieval_ready,
        "mode": mode,
        "components": {
            "database": database_ready,
            "embedding": embedding_ready,
            "retrieval": retrieval_ready,
            "answer": answer_ready,
            "gemini_configured": gemini_configured,
            "gemini_enabled": settings.effective_gemini_enabled,
        },
    }
