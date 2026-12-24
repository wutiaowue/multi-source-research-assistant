import json
import logging
import os
import re
import socket
import subprocess
import tempfile
from ipaddress import ip_address
from pathlib import Path
from time import sleep
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from pydantic_core import PydanticCustomError

logger = logging.getLogger(__name__)
BUILTIN_MODEL = "deepseek-flash"
MODEL_ID = r"^[a-z0-9][a-z0-9._-]{0,39}$"
MODEL_NAME = r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}$"
PROVIDER_NAME = r"^[a-z0-9][a-z0-9_-]{0,19}$"
DEEPSEEK_URL = "https://api.deepseek.com"
DEFAULT_MAX_OUTPUT = 8192


class EndpointResolutionError(ValueError):
    pass


def endpoint_host(value: str) -> str:
    try:
        url = urlsplit(value)
        host = url.hostname
        if (url.scheme != "https" or not host or url.port == 0 or "@" in url.netloc
                or re.search(r"[\s\\?#]", value) or any(ord(char) < 32 for char in value)):
            raise ValueError
    except ValueError:
        raise ValueError("Base URL 必须为 HTTPS 且不能包含用户信息、查询参数或片段") from None
    host = host.lower().rstrip(".")
    if "%" in host or host.split(".")[0] in {"localhost", "metadata", "instance-data"} \
            or host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")):
        raise ValueError("Base URL 必须使用公网地址")
    try:
        address = ip_address(host)
    except ValueError:
        if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host):
            raise ValueError("Base URL 必须使用公网域名或地址") from None
    else:
        require_public_address(address)
    return host


def require_public_address(address):
    address = getattr(address, "ipv4_mapped", None) or address
    if (not address.is_global or address.is_multicast or address.is_reserved
            or getattr(address, "sixtofour", None) or getattr(address, "teredo", None)):
        raise ValueError("Base URL 必须使用公网地址")


def resolve_public_address(host: str, port: int = 443) -> str:
    try:
        addresses = [ip_address(result[4][0]) for result in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except (OSError, ValueError):
        raise EndpointResolutionError("Base URL 的域名无法解析") from None
    if not addresses:
        raise EndpointResolutionError("Base URL 的域名无法解析")
    for address in addresses:
        require_public_address(address)
    return str(addresses[0])


class ModelInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    id: str | None = Field(default=None, pattern=MODEL_ID)
    label: str = Field(min_length=1, max_length=40)
    model: str = Field(pattern=MODEL_NAME)
    provider: str = Field(default="deepseek", pattern=PROVIDER_NAME)
    base_url: str = Field(default="", max_length=512)
    api_key: str = Field(default="", max_length=1024, repr=False)
    context_window: int = Field(ge=1024, le=10_000_000)
    max_output: int = Field(default=DEFAULT_MAX_OUTPUT, ge=1, le=1_000_000)
    compact_threshold: int = Field(default=0, ge=0, le=10_000_000)
    supports_thinking: bool = True

    @model_validator(mode="before")
    @classmethod
    def legacy_defaults(cls, values):
        if not isinstance(values, dict):
            return values
        values = values.copy()
        if values.get("base_url"):
            values.setdefault("provider", "custom")
        if isinstance(window := values.get("context_window"), int) and window >= 1024:
            values.setdefault("max_output", min(DEFAULT_MAX_OUTPUT, window))
        return values

    @model_validator(mode="after")
    def check_budget(self):
        if self.max_output > self.context_window:
            raise PydanticCustomError("max_output_window", "最大输出不能大于上下文窗口")
        if self.compact_threshold > self.context_window:
            raise PydanticCustomError("compact_window", "压缩阈值不能大于上下文窗口")
        return self

    @field_validator("label")
    @classmethod
    def check_label(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("显示名不能为空")
        return value.strip()

    @field_validator("base_url")
    @classmethod
    def check_url(cls, value: str) -> str:
        if value:
            endpoint_host(value)
        return value


class ModelConfig(ModelInput):
    model_config = ConfigDict(frozen=True)
    id: str = Field(pattern=MODEL_ID)
    builtin: bool = False


BUILTIN = ModelConfig(
    id=BUILTIN_MODEL, label="DeepSeek Flash", model=BUILTIN_MODEL, context_window=128000, builtin=True,
)


def protect_file(path: Path):
    if os.name != "nt":
        path.chmod(0o600)
        return
    # Windows chmod only changes the read-only bit. Restrict the DACL before writing any keys.
    import csv

    identity = subprocess.check_output(["whoami", "/user", "/fo", "csv", "/nh"], text=True)
    sid = next(csv.reader(identity.splitlines()))[1]
    subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"*{sid}:F"],
                   check=True, capture_output=True)


def replace_registry_file(source: Path, target: Path):
    for delay in (0.025, 0.05, 0.1, 0):
        try:
            source.replace(target)
            return
        except PermissionError:
            if not delay:
                raise
            sleep(delay)


class ModelRegistry:
    def __init__(self, path: Path, preferred_default: str):
        self.path = path
        self.models = {BUILTIN.id: BUILTIN}
        self.default = BUILTIN.id
        self.preferred_default = preferred_default

    def load(self):
        self.models = {BUILTIN.id: BUILTIN}
        self.default = BUILTIN.id
        try:
            self.path.stat()
            protect_file(self.path)
            stored = json.loads(self.path.read_text(encoding="utf-8"))
            parsed = [ModelConfig.model_validate(item) for item in stored["models"]]
            models = {entry.id: entry for entry in parsed}
            builtin = models.setdefault(BUILTIN.id, BUILTIN)
            if (len({entry.id for entry in parsed}) != len(parsed) or builtin.model != BUILTIN.model
                    or builtin.api_key or builtin.base_url or builtin.provider != BUILTIN.provider
                    or not builtin.builtin
                    or any(item.builtin and item.id != BUILTIN.id for item in models.values())):
                raise ValueError
            default = stored.get("default")
            self.default = next((item for item in (default, self.preferred_default)
                                 if isinstance(item, str) and item in models), BUILTIN.id)
            self.models = models
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
            logger.warning("模型注册表缺失或不可读，已使用内置模型")

    def save(self, models: dict[str, ModelConfig], default: str):
        temp_path = None
        try:
            descriptor, name = tempfile.mkstemp(prefix=".models-", dir=self.path.parent)
            temp_path = Path(name)
            with os.fdopen(descriptor, "w", encoding="utf-8") as output:
                protect_file(temp_path)
                json.dump({"default": default, "models": [item.model_dump() for item in models.values()]},
                          output, ensure_ascii=False, indent=2)
                output.flush()
                os.fsync(output.fileno())
            replace_registry_file(temp_path, self.path)
        except (OSError, subprocess.SubprocessError):
            raise OSError("无法保存模型配置") from None
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        self.models, self.default = models, default

    def upsert(self, incoming: ModelInput):
        model_id = incoming.id or f"custom-{uuid4().hex}"
        previous = self.models.get(model_id)
        builtin = model_id == BUILTIN.id
        if builtin and (incoming.model != BUILTIN.model or incoming.base_url or incoming.api_key
                        or incoming.provider != BUILTIN.provider):
            raise ValueError("内置模型仅可修改显示名、窗口、最大输出、压缩阈值和深度思考")
        values = incoming.model_dump()
        if previous:
            values["base_url"] = values["base_url"] if "base_url" in incoming.model_fields_set else previous.base_url
            if "provider" not in incoming.model_fields_set:
                values["provider"] = previous.provider
            values["api_key"] = values["api_key"] or previous.api_key
        values.update(id=model_id, builtin=builtin)
        self.save(self.models | {model_id: ModelConfig.model_validate(values)}, self.default)

    def public_list(self, fallback_key: str):
        return {
            "default": self.default,
            "models": [{**item.model_dump(exclude={"api_key"}), "has_key": bool(item.api_key or fallback_key)}
                       for item in self.models.values()],
        }


def parse_model(payload) -> ModelInput:
    try:
        return ModelInput.model_validate(payload)
    except ValidationError as exc:
        error = exc.errors(include_url=False, include_input=False)[0]
        field = error["loc"][0] if error["loc"] else None
        reasons = {
            "id": "模型 ID 格式无效", "label": "显示名须为 1 至 40 字", "model": "上游模型名格式无效",
            "base_url": "Base URL 必须为无凭据的公网 HTTPS 地址",
            "api_key": "API Key 格式无效", "context_window": "上下文窗口须为 1024 至 10000000 的整数",
            "provider": "提供商格式无效", "max_output": "最大输出须为 1 至 1000000 的整数",
            "compact_threshold": "压缩阈值须为 0 至 10000000 的整数",
            "max_output_window": "最大输出不能大于上下文窗口", "compact_window": "压缩阈值不能大于上下文窗口",
            "supports_thinking": "深度思考须为布尔值",
        }
        raise ValueError(reasons.get(field or error["type"], "模型配置格式无效")) from None
