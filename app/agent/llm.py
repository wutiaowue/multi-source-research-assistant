from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_deepseek import ChatDeepSeek

from ..config import Settings


class ResearchDeepSeek(ChatDeepSeek):
    def _get_request_payload(self, input_: LanguageModelInput, *, stop=None, **kwargs):
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        if payload.get("tools") and (self.extra_body or {}).get("thinking", {}).get("type") == "enabled":
            for message, wire in zip(self._convert_input(input_).to_messages(), payload["messages"], strict=True):
                if isinstance(message, AIMessage):
                    wire["reasoning_content"] = message.additional_kwargs.get("reasoning_content") or ""
        return payload


def create_llm(settings: Settings, *, thinking: bool = True) -> ChatDeepSeek:
    if not settings.deepseek_key:
        raise ValueError("请在 .env 配置 DEEPSEEK_API_KEY")
    return ResearchDeepSeek(
        model="deepseek-flash", api_key=settings.deepseek_key, timeout=45 if thinking else 8,
        max_retries=1 if thinking else 0, temperature=None if thinking else 0.1,
        extra_body={"thinking": {"type": "enabled" if thinking else "disabled"}},
    )
