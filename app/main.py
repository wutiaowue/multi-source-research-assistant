import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .agent.main_agent import build_agent
from .api.auth import install_auth
from .api.daily import daily_router
from .api.errors import CodedError, coded_error_response
from .api.files import file_router
from .api.health import health_router
from .api.history import HistoryCompression, history_router
from .api.models import model_router
from .api.origin import ProxyOriginHost, install_origin_policy
from .api.task_uploads import UploadSizeLimit
from .api.tasks import task_router
from .config import ROOT, Settings
from .daily_news import schedule
from .services.daily import DailyStore
from .services.tasks import TaskService
from .voice import transcribe_voice

logger = logging.getLogger(__name__)


def create_app(*, data_dir: Path = ROOT / "workspace-data", agent_factory=build_agent, settings=None,
               enable_daily_schedule: bool = False):
    settings = settings or Settings.load()
    service = TaskService(data_dir, settings, agent_factory)
    daily = DailyStore(data_dir / "daily.sqlite3")

    @asynccontextmanager
    async def lifespan(_app):
        if not settings.app_token:
            logger.error("工作区不可用：请在后端配置 APP_TOKEN 后重启")
        for name in ("httpx", "httpx2", "httpcore"):
            logging.getLogger(name).setLevel(logging.WARNING)
        async with service.lifespan():
            daily.start()
            daily_enabled = enable_daily_schedule and settings.daily_scheduler
            scheduled = asyncio.create_task(schedule(daily)) if daily_enabled else None
            try:
                yield
            finally:
                if scheduled:
                    scheduled.cancel()
                    with suppress(asyncio.CancelledError):
                        await scheduled

    app = FastAPI(title="多源研报助手", lifespan=lifespan)
    app.add_exception_handler(CodedError, coded_error_response)
    app.add_middleware(HistoryCompression, minimum_size=1024)
    app.add_middleware(UploadSizeLimit)

    @app.middleware("http")
    async def limit_submissions(request: Request, call_next):
        if request.method != "POST" or request.url.path != "/api/tasks":
            return await call_next(request)
        if not service.reserve_submission():
            return JSONResponse({"detail": "任务队列已满，请稍后重试"}, status_code=429)
        try:
            return await call_next(request)
        finally:
            service.release_submission()

    public_base = urlsplit(settings.public_base_url)
    install_auth(app, settings.app_token, proxy_token=settings.proxy_token, proxy_host=public_base.hostname)
    install_origin_policy(app, settings.allowed_hosts)
    if settings.proxy_origin_host:
        app.add_middleware(ProxyOriginHost, upstream_host=settings.proxy_origin_host, public_host=public_base.netloc)
    app.add_api_websocket_route("/ws/voice/transcribe", transcribe_voice)
    app.include_router(health_router(settings, service))
    app.include_router(history_router(service))
    app.include_router(daily_router(daily))
    app.include_router(task_router(service))
    app.include_router(model_router(service))
    app.include_router(file_router(service))
    return app


app = create_app(enable_daily_schedule=True)
