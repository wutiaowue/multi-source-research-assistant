import asyncio
import re

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..agent.llm import pin_async_model_request
from ..models import DEEPSEEK_URL, MODEL_NAME, PROVIDER_NAME, EndpointResolutionError, ModelRegistry, endpoint_host
from .schema import ModelDiscoveryItem, ModelDiscoveryResponse


class ModelConnection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    provider: str = Field(pattern=PROVIDER_NAME)
    base_url: str = Field(default="", max_length=512)
    api_key: str = Field(default="", max_length=1024, repr=False)


def positive_field(item: dict, fields: tuple[str, ...], limit: int, minimum: int = 1) -> int | None:
    return next((value for field in fields
                 if type(value := item.get(field)) is int and minimum <= value <= limit), None)


def model_options(payload, key: str) -> ModelDiscoveryResponse:
    entries = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(entries, list) and isinstance(payload, dict):
        entries = payload.get("models")
    if not isinstance(entries, list):
        raise HTTPException(502, "该地址未返回 OpenAI 兼容的模型列表")
    models: dict[str, ModelDiscoveryItem] = {}
    for item in entries:
        if not isinstance(item, dict):
            continue
        model_id = item.get("id") or item.get("name")
        if not isinstance(model_id, str) or not re.fullmatch(MODEL_NAME, model_id) or key in model_id:
            continue
        model: ModelDiscoveryItem = {"id": model_id}
        if window := positive_field(item, ("context_length", "context_window", "max_context_length"), 10_000_000, 1024):
            model["context_window"] = window
        if output := positive_field(item, ("max_output_tokens", "max_completion_tokens"), 1_000_000):
            model["max_output"] = output
        models.setdefault(model_id, model)
    return {"models": list(models.values())}


def existing_key(connection: ModelConnection, base: str, registry: ModelRegistry, deepseek_key: str) -> str:
    for item in registry.models.values():
        target = item.base_url.rstrip("/") or (DEEPSEEK_URL if item.provider == "deepseek" else "")
        if item.provider == connection.provider and target == base and item.api_key:
            return item.api_key
    if connection.provider == "deepseek" and base in {DEEPSEEK_URL, f"{DEEPSEEK_URL}/v1"}:
        return deepseek_key
    return ""


async def discover_models(payload, registry: ModelRegistry, deepseek_key: str) -> ModelDiscoveryResponse:
    try:
        connection = ModelConnection.model_validate(payload)
    except ValidationError:
        raise HTTPException(422, "提供商、Base URL 或 API Key 格式无效") from None
    base = connection.base_url.rstrip("/") or (DEEPSEEK_URL if connection.provider == "deepseek" else "")
    if not base:
        raise HTTPException(422, "请填写 Base URL")
    try:
        endpoint_host(base)
        key = connection.api_key or existing_key(connection, base, registry, deepseek_key)
        if not key:
            raise HTTPException(422, "请填写 API Key")
        if not key.isascii() or any(ord(char) < 33 or ord(char) > 126 for char in key):
            raise HTTPException(422, "API Key 格式无效")
        async with asyncio.timeout(8), httpx.AsyncClient(
            timeout=6, trust_env=False, follow_redirects=False, event_hooks={"request": [pin_async_model_request]},
        ) as client:
            response = await client.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"})
    except (TimeoutError, httpx.HTTPError, EndpointResolutionError):
        raise HTTPException(502, "无法连接模型服务") from None
    except (ValueError, httpx.InvalidURL):
        raise HTTPException(422, "Base URL 必须为无凭据的公网 HTTPS 地址") from None
    if response.status_code in (401, 403):
        raise HTTPException(422, "API Key 无效或无权访问该服务")
    if not response.is_success:
        raise HTTPException(502, f"模型服务返回错误（{response.status_code}）")
    try:
        return model_options(response.json(), key)
    except ValueError:
        raise HTTPException(502, "该地址未返回 OpenAI 兼容的模型列表") from None
