from langchain_deepseek import ChatDeepSeek

from ..config import Settings


def create_llm(settings: Settings) -> ChatDeepSeek:
    if not settings.deepseek_key:
        raise ValueError("请在 .env 配置 DEEPSEEK_API_KEY")
    return ChatDeepSeek(
        model="deepseek-flash", api_key=settings.deepseek_key, timeout=45, max_retries=1,
        extra_body={"thinking": {"type": "disabled"}},
    )
