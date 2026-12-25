from fastapi import APIRouter

from app.api.routes.ask import router as ask_router
from app.api.routes.audit import router as audit_router
from app.api.routes.auth import router as auth_router
from app.api.routes.chunks import router as chunks_router
from app.api.routes.documents import router as documents_router
from app.api.routes.followups import router as followups_router
from app.api.routes.health import router as health_router
from app.api.routes.previews import router as previews_router
from app.api.routes.search import router as search_router


api_router = APIRouter()
api_router.include_router(ask_router)
api_router.include_router(audit_router)
api_router.include_router(auth_router)
api_router.include_router(chunks_router)
api_router.include_router(documents_router)
api_router.include_router(followups_router)
api_router.include_router(health_router)
api_router.include_router(previews_router)
api_router.include_router(search_router)
