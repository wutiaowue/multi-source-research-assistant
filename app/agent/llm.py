import asyncio

import httpx
from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_deepseek import ChatDeepSeek

from ..config import Settings
from ..models import BUILTIN, ModelConfig, endpoint_host, resolve_public_address


class ResearchDeepSeek(ChatDeepSeek):
    def _get_request_payload(self, input_: LanguageModelInput, *, stop=None, **kwargs):
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        if payload.get("tools") and (self.extra_body or {}).get("thinking", {}).get("type") == "enabled":
            for message, wire in zip(self._convert_input(input_).to_messages(), payload["messages"], strict=True):
                if isinstance(message, AIMessage):
                    wire["reasoning_content"] = message.additional_kwargs.get("reasoning_content") or ""
        return payload


def pin_model_request(request: httpx.Request):
    host = endpoint_host(str(request.url))
    address = resolve_public_address(host, request.url.port or 443)
    request.extensions["sni_hostname"] = host
    request.url = request.url.copy_with(host=address)


async def pin_async_model_request(request: httpx.Request):
    await asyncio.to_thread(pin_model_request, request)


def create_llm(settings: Settings, *, thinking: bool = True, model: ModelConfig | None = None) -> ChatDeepSeek:
    model = model or BUILTIN
    key = model.api_key or settings.deepseek_key
    if not key:
        raise ValueError("请在 .env 配置 DEEPSEEK_API_KEY")
    timeout = 45 if thinking else 8
    clients = {}
    if model.base_url:
        # Connect to the validated address while retaining the original HTTP Host and TLS identity.
        options = {"timeout": timeout, "trust_env": False, "limits": httpx.Limits(max_keepalive_connections=0)}
        clients = {
            "http_client": httpx.Client(**options, event_hooks={"request": [pin_model_request]}),
            "http_async_client": httpx.AsyncClient(**options, event_hooks={"request": [pin_async_model_request]}),
        }
    return ResearchDeepSeek(
        model=model.model, base_url=model.base_url or None, api_key=key, timeout=timeout, max_tokens=model.max_output,
        max_retries=1 if thinking else 0, temperature=None if thinking else 0.1,
        extra_body={"thinking": {"type": "enabled" if thinking and model.supports_thinking else "disabled"}},
        **clients,
    )
