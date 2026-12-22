import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

from .evidence import web_url

ROOT = Path(__file__).resolve().parents[1]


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

    def __post_init__(self):
        if self.public_base_url:
            if not web_url(self.public_base_url):
                raise ValueError("PUBLIC_BASE_URL 必须是有效的 HTTP(S) 站点地址")
            url = urlsplit(self.public_base_url)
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
        return cls(
            deepseek_key=os.getenv("DEEPSEEK_API_KEY", ""),
            mineru_token=os.getenv("MINERU_API_TOKEN", "").strip(),
            tavily_key=os.getenv("TAVILY_API_KEY", ""),
            ragflow_url=os.getenv("RAGFLOW_API_URL", "").rstrip("/"),
            ragflow_key=os.getenv("RAGFLOW_API_KEY", ""),
            ragflow_chat_id=os.getenv("RAGFLOW_CHAT_ID", ""),
            mysql_host=os.getenv("MYSQL_HOST", "127.0.0.1"),
            mysql_port=int(os.getenv("MYSQL_PORT", "3307")),
            mysql_user=os.getenv("MYSQL_USER", "research_reader"),
            mysql_password=os.getenv("MYSQL_PASSWORD", ""),
            mysql_database=os.getenv("MYSQL_DATABASE", "research"),
            daily_scheduler=os.getenv("AI_DAILY_SCHEDULER", "").strip() == "1",
            app_token=os.getenv("APP_TOKEN", "").strip(),
            allowed_hosts=tuple(host for value in os.getenv("APP_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
                                if (host := value.strip().lower())),
            public_base_url=os.getenv("PUBLIC_BASE_URL", "").strip(),
        )
