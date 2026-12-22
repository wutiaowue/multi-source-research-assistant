from fastapi import APIRouter, Request, Response

from ..config import Settings


def health_router(settings: Settings):
    router = APIRouter()

    @router.get("/api/health")
    def health(request: Request, response: Response, detail: bool = False):
        response.headers["Cache-Control"] = "no-store"
        if detail and getattr(request.state, "workspace_authenticated", False):
            return {"status": "ok", "services": settings.services}
        return {"status": "ok"}

    return router
