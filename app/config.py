import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

from .evidence import web_url
from .models import BUILTIN_MODEL, endpoint_host

ROOT = Path(__file__).resolve().parents[1]


def configured_url(value: str, name: str):
    if not web_url(value):
        raise ValueError(f"{name} 必须是有效的 HTTP(S) 地址")
    url = urlsplit(value)
    try:
        port = url.port
    except ValueError:
        raise ValueError(f"{name} 的端口无效") from None
    if port == 0:
        raise ValueError(f"{name} 的端口无效")
    return url


@dataclass(frozen=True)
class Settings:
    deepseek_key: str
    mineru_token: str
    tavily_key: str
    ragflow_url: str
    ragflow_key: str
    ragflow_chat_id: str
    mysql_host: str
    mysql_port: int
    mysql_user: str
    mysql_password: str
    mysql_database: str
    daily_scheduler: bool = False
    app_token: str = ""
    allowed_hosts: tuple[str, ...] = ("127.0.0.1", "localhost")
    public_base_url: str = ""
    default_model: str = BUILTIN_MODEL
    proxy_token: str = ""
    proxy_origin_host: str = ""
    tavily_proxy: str | None = None

    def __post_init__(self):
        if not 1 <= self.mysql_port <= 65535:
            raise ValueError("MYSQL_PORT 必须是 1 至 65535 的整数")
        if not self.allowed_hosts:
            raise ValueError("APP_ALLOWED_HOSTS 至少需要一个主机名")
        if self.ragflow_url:
            configured_url(self.ragflow_url, "RAGFLOW_API_URL")
        if self.tavily_proxy:
            configured_url(self.tavily_proxy, "TAVILY_HTTPS_PROXY")
        if self.proxy_token and not self.public_base_url:
            raise ValueError("配置 APP_PROXY_TOKEN 时需要设置 PUBLIC_BASE_URL")
        if self.proxy_origin_host:
            if not self.proxy_token or endpoint_host(f"https://{self.proxy_origin_host}") != self.proxy_origin_host:
                raise ValueError("APP_PROXY_ORIGIN_HOST 需要公网主机名和 APP_PROXY_TOKEN")
        if self.public_base_url:
            url = configured_url(self.public_base_url, "PUBLIC_BASE_URL")
            if url.path not in ("", "/") or url.query or url.fragment:
                raise ValueError("PUBLIC_BASE_URL 仅接受站点源地址")

    @property
    def services(self) -> dict[str, bool]:
        return {
            "deepseek": bool(self.deepseek_key),
            "web": bool(self.tavily_key),
            "database": bool(self.mysql_password),
            "knowledge": bool(self.ragflow_key and self.ragflow_url),
        }

    @classmethod
    def load(cls):
        load_dotenv(ROOT / ".env")
        try:
            mysql_port = int(os.getenv("MYSQL_PORT", "3307"))
        except ValueError:
            raise ValueError("MYSQL_PORT 必须是 1 至 65535 的整数") from None
        return cls(
            deepseek_key=os.getenv("DEEPSEEK_API_KEY", ""),
            mineru_token=os.getenv("MINERU_API_TOKEN", "").strip(),
            tavily_key=os.getenv("TAVILY_API_KEY", ""),
            tavily_proxy=os.getenv("TAVILY_HTTPS_PROXY", "").strip() or None,
            ragflow_url=os.getenv("RAGFLOW_API_URL", "").strip().rstrip("/"),
            ragflow_key=os.getenv("RAGFLOW_API_KEY", ""),
            ragflow_chat_id=os.getenv("RAGFLOW_CHAT_ID", ""),
            mysql_host=os.getenv("MYSQL_HOST", "127.0.0.1"),
            mysql_port=mysql_port,
            mysql_user=os.getenv("MYSQL_USER", "research_reader"),
            mysql_password=os.getenv("MYSQL_PASSWORD", ""),
            mysql_database=os.getenv("MYSQL_DATABASE", "research"),
            daily_scheduler=os.getenv("AI_DAILY_SCHEDULER", "").strip() == "1",
            app_token=os.getenv("APP_TOKEN", "").strip(),
            allowed_hosts=tuple(host for value in os.getenv("APP_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
                                if (host := value.strip().lower())),
            public_base_url=os.getenv("PUBLIC_BASE_URL", "").strip(),
            default_model=os.getenv("MODEL_DEFAULT", BUILTIN_MODEL).strip(),
            proxy_token=os.getenv("APP_PROXY_TOKEN", "").strip(),
            proxy_origin_host=os.getenv("APP_PROXY_ORIGIN_HOST", "").strip().lower(),
        )
