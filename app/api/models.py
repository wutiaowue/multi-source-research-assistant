import asyncio
from contextlib import contextmanager
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request

from ..models import parse_model, resolve_public_address
from ..services.tasks import TaskService
from .model_discovery import discover_models
from .schema import ModelDiscoveryResponse, ModelListResponse


async def model_body(request: Request):
    try:
        return await request.json()
    except ValueError:
        raise HTTPException(422, "模型配置须为有效的 JSON") from None


@contextmanager
def saving_model():
    try:
        yield
    except OSError:
        raise HTTPException(500, "无法保存模型配置") from None


def model_router(service: TaskService):
    router = APIRouter(prefix="/api/models")
    registry = service.models

    @router.get("")
    async def list_models() -> ModelListResponse:
        return registry.public_list(service.settings.deepseek_key)

    @router.post("")
    async def save_model(request: Request) -> ModelListResponse:
        try:
            model = parse_model(await model_body(request))
            if model.base_url:
                url = urlsplit(model.base_url)
                await asyncio.to_thread(resolve_public_address, url.hostname, url.port or 443)
            with saving_model():
                registry.upsert(model)
            service.invalidate_model(model.id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        return await list_models()

    @router.post("/default")
    async def set_default(request: Request) -> ModelListResponse:
        payload = await model_body(request)
        model_id = payload.get("id") if isinstance(payload, dict) else None
        if not isinstance(model_id, str) or model_id not in registry.models:
            raise HTTPException(422, "未知模型")
        with saving_model():
            registry.save(registry.models, model_id)
        return await list_models()

    @router.post("/discover")
    async def discover(request: Request) -> ModelDiscoveryResponse:
        return await discover_models(await model_body(request), registry, service.settings.deepseek_key)

    @router.delete("/{model_id}")
    async def delete_model(model_id: str) -> ModelListResponse:
        model = registry.models.get(model_id)
        if model is None:
            raise HTTPException(422, "未知模型")
        if model.builtin:
            raise HTTPException(403, "不能删除内置模型")
        if model_id == registry.default:
            raise HTTPException(409, "请先切换默认模型")
        remaining = {key: item for key, item in registry.models.items() if key != model_id}
        with saving_model():
            registry.save(remaining, registry.default)
        service.invalidate_model(model_id)
        return await list_models()

    return router
