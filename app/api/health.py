import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from time import monotonic, perf_counter

import mysql.connector
from fastapi import APIRouter, HTTPException, Request, Response
from httpx import AsyncClient, HTTPError, HTTPStatusError, TimeoutException
from mysql.connector.errors import ConnectionTimeoutError, ReadTimeoutError, WriteTimeoutError
from pydantic import AwareDatetime

from ..config import Settings
from ..services.tasks import TaskService

PROBE_CACHE_SECONDS = 30


def probe_mysql(settings: Settings) -> str | None:
    try:
        with mysql.connector.connect(
            host=settings.mysql_host, port=settings.mysql_port, user=settings.mysql_user,
            password=settings.mysql_password, database=settings.mysql_database,
            connection_timeout=1, read_timeout=1, write_timeout=1,
        ) as connection, connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except (ConnectionTimeoutError, ReadTimeoutError, WriteTimeoutError):
        return "timeout"
    except mysql.connector.Error as exc:
        return "auth" if exc.errno in (1044, 1045) else "connection"
    return None


async def probe_provider(url: str, key: str, valid: Callable[[dict], bool], params: dict | None = None, *,
                         timeout: float = 2, proxy: str | None = None) -> str | None:
    try:
        async with (
            asyncio.timeout(timeout + 1),
            AsyncClient(timeout=timeout, proxy=proxy, trust_env=proxy is None) as client,
        ):
            response = await client.get(url, headers={"Authorization": f"Bearer {key}"}, params=params)
            response.raise_for_status()
            payload = response.json()
    except (TimeoutError, TimeoutException):
        return "timeout"
    except HTTPStatusError as exc:
        if exc.response.status_code in (401, 403):
            return "auth"
        return "rate_limit" if exc.response.status_code == 429 else "response"
    except HTTPError:
        return "connection"
    except ValueError:
        return "response"
    return None if isinstance(payload, dict) and valid(payload) else "response"


def valid_ragflow_chats(payload: dict) -> bool:
    data = payload.get("data")
    if isinstance(data, dict):
        data = data.get("chats")
    return payload.get("code") == 0 and isinstance(data, list)


async def probe_result(name: str, previous: dict, probe: Awaitable[str | None]):
    started = perf_counter()
    error = await probe
    timestamp = datetime.now(UTC).isoformat()
    result = {
        "configured": True, "ok": error is None,
        "latency_ms": round((perf_counter() - started) * 1000), "last_probed_at": timestamp,
    }
    if error:
        result.update(error=error, last_failure_at=timestamp)
    elif last_failure_at := previous.get("last_failure_at"):
        result["last_failure_at"] = last_failure_at
    return name, result


async def probe_sources(settings: Settings, configured: dict[str, bool], sources: dict[str, dict]):
    checks = []
    if configured["database"]:
        checks.append(probe_result("mysql", sources["mysql"], asyncio.to_thread(probe_mysql, settings)))
    if configured["web"]:
        checks.append(probe_result("tavily", sources["tavily"], probe_provider(
            "https://api.tavily.com/usage", settings.tavily_key,
            lambda data: any(isinstance(data.get(field), dict) for field in ("key", "account")),
            timeout=5, proxy=settings.tavily_proxy,
        )))
    if configured["knowledge"]:
        checks.append(probe_result("ragflow", sources["ragflow"], probe_provider(
            f"{settings.ragflow_url}/api/v1/chats", settings.ragflow_key, valid_ragflow_chats,
            {"page": 1, "page_size": 1},
        )))
    return dict(await asyncio.gather(*checks))


def health_router(settings: Settings, task_service: TaskService):
    router = APIRouter()
    configured = settings.services
    sources: dict[str, dict] = {
        "tavily": {"configured": configured["web"]},
        "mysql": {"configured": configured["database"]},
        "ragflow": {"configured": configured["knowledge"]},
        "mineru": {"configured": bool(settings.mineru_token)},
    }
    probe_lock = asyncio.Lock()
    last_probed: float | None = None

    async def refresh_sources():
        nonlocal last_probed
        async with probe_lock:
            if last_probed is not None and monotonic() - last_probed < PROBE_CACHE_SECONDS:
                return
            sources.update(await probe_sources(settings, configured, sources))
            last_probed = monotonic()

    @router.get("/api/health")
    async def health(request: Request, response: Response, detail: bool = False, probe: bool = False,
                     usage_start: AwareDatetime | None = None, usage_end: AwareDatetime | None = None):
        response.headers["Cache-Control"] = "no-store"
        if not detail or not getattr(request.state, "workspace_authenticated", False):
            return {"status": "ok"}
        result = {}
        if usage_start is not None or usage_end is not None:
            if (usage_start is None or usage_end is None
                    or not timedelta(0) < usage_end - usage_start <= timedelta(hours=26)):
                raise HTTPException(422, "请提供有效的用量统计时间范围")
            result["usage"] = await asyncio.to_thread(task_service.history.daily_usage, usage_start, usage_end)
        if probe:
            await refresh_sources()
        return {
            "status": "ok", "services": configured, "sources": sources,
            "active_task_count": sum(task.state in {"queued", "running"} for task in task_service.tasks.values()),
            **result,
        }

    return router
