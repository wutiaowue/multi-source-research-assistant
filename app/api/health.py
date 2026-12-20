from fastapi import APIRouter

from ..config import Settings


def health_router(settings: Settings):
    router = APIRouter()

    @router.get("/api/health")
    def health():
        return {"status": "ok", "services": settings.services}

    return router
