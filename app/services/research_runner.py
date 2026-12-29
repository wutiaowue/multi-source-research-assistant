from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from functools import partial
from time import monotonic
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from openai import APIConnectionError, APITimeoutError

from ..agent.main_agent import build_agent
from ..agent.prompts import INCOMPLETE_RESEARCH, turn_message, unavailable_sources
from ..config import ROOT, Settings
from ..tools.mysql import MONTH
from ..tools.tavily import MAX_WEB_QUERIES, MAX_WEB_READS
from .context import task_context
from .context_compact import force_compact, is_context_overflow, maybe_compact
from .reports import deliver_report
from .rulebooks import rulebook_context
from .session_state import session_context
from .state import TOOL_PROGRESS, ResearchTask, Session

if TYPE_CHECKING:
    from .tasks import TaskService

logger = logging.getLogger(__name__)
WEB_LOOKUP_SECONDS = 190
TOOL_FIELDS = {
    "search_web": {"query": "查询", "official_domain": "官方站点"}, "search_knowledge": {"question": "查询"},
    "read_web_source": {"evidence_id": "来源", "focus": "核对重点"},
    "read_uploaded_file": {"filename": "附件"},
    "lookup_monthly_sales": {"start_month": "开始月份", "end_month": "结束月份"},
}
EXPERTS = {"web-research", "database-research", "knowledge-research", "general-purpose"}
URL = re.compile(r"https?://[^\s<>\]）。，、]+", re.IGNORECASE)
ABSOLUTE_PATH = re.compile(
    r"(?<![\w/])(?<!http:)(?<!https:)(?:[A-Z]:[\\/]|\\\\|//|/|file:/+)[^\s<>\"'`）。，、]+",
    re.IGNORECASE,
)
SECRETS = re.compile(
    r"\b(?:[\w-]*(?:token|api[_-]?key|secret|password|passwd)[\w-]*\s*[:=]\s*['\"]?"
    r"|bearer\s+|(?:sk|tvly)[_-]|(?:ghp|gho|github_pat)_)[^\s&;,<>\"'`）。，、]+", re.IGNORECASE,
)
DRAFT_SCOPE = re.compile(r"^[ \t]*```[ \t]*scope-check\b", re.IGNORECASE | re.MULTILINE)


class DraftStream:
    def __init__(self, task: ResearchTask):
        self.task = task
        self.message_id: str | None = None
        self.text = ""
        self.blocked = False
        self.sent_length = 0
        self.sent_at = float("-inf")

    def discard(self):
        self.blocked = True
        self.text = ""
        self.sent_length = 0
        self.sent_at = float("-inf")
        if self.task.draft:
            self.task.draft = ""
            self.task.changed.set()

    def offer(self, chunk: AIMessageChunk):
        if chunk.id != self.message_id:
            self.discard()
            self.message_id = chunk.id
            self.blocked = False
        if chunk.tool_calls or chunk.tool_call_chunks:
            self.discard()
        if self.blocked or not chunk.text:
            return
        self.text += chunk.text
        if scope := DRAFT_SCOPE.search(self.text):
            self.blocked = True
            self.text = self.text[:scope.start()]
        prefix, newline, tail = self.text.rpartition("\n")
        visible = prefix + newline if tail.strip() and "```scope-check".startswith(tail.strip().lower()) else self.text
        if visible == self.task.draft:
            return
        self.task.draft = visible
        now = monotonic()
        if now - self.sent_at >= 0.1 or len(visible) - self.sent_length >= 120:
            self.sent_at = now
            self.sent_length = len(visible)
            self.task.changed.set()


def interruption_message(task: ResearchTask, exc: Exception) -> str:
    if isinstance(exc, TimeoutError):
        message = "任务超过执行时限"
    elif isinstance(exc, (httpx.TimeoutException, APITimeoutError)):
        message = "模型响应超时"
    else:
        message = "模型连接中断"
    if task.web_finding:
        message += f"。已执行 {task.web_queries} 次网页检索。网页专家发现：{task.web_finding}"
    return message


async def execute(service: TaskService, task: ResearchTask, session: Session):
    task.state = "running"
    task.web_deadline = asyncio.get_running_loop().time() + WEB_LOOKUP_SECONDS
    missing = unavailable_sources(service.settings)
    notice = f"。{missing}不可用，无法补充这些来源的证据。" if missing else ""
    task.publish("running", "开始分析研究问题" + notice)
    context = None
    try:
        service.history.save(task.turn())
        async with asyncio.timeout(300):
            with task_context(task, session):
                result = await research(service, task, session)
            checkpoint_id = await service.latest_checkpoint(session.id)
            chat_settings = service.settings if service.agent_factory is build_agent else None

            async def finish_context():
                nonlocal context
                session.checkpoint_id = checkpoint_id
                if checkpoint_id:
                    session.legacy_messages = []
                try:
                    if task.model_config is not None:
                        await maybe_compact(service, task, session, task.model_config, after_turn=True)
                except Exception as exc:
                    logger.warning("Could not compact context after task %s (%s)", task.id, type(exc).__name__)
                finally:
                    context = session_context(session)

            if result.lstrip().startswith(INCOMPLETE_RESEARCH):
                gaps = redact_event_text(result.strip(), sensitive=event_secrets(
                    service.settings, task.model_config.api_key if task.model_config else "",
                ))
                task.settle("failed", " ".join(gaps.split())[:600])
                await finish_context()
            else:
                await deliver_report(task, result, session.evidence, service.settings.public_base_url, service.data_dir,
                                     chat_settings, task.reply_style, task.model_config, finish_context)
    except asyncio.CancelledError:
        if service.stopping:
            task.settle("failed", "服务已停止，任务中断。")
        else:
            task.settle("cancelled", "任务已取消")
        raise
    except (TimeoutError, httpx.TransportError, APIConnectionError) as exc:
        logger.warning("Research task %s interrupted (%s)", task.id, type(exc).__name__)
        task.settle("failed", interruption_message(task, exc))
    except Exception as exc:
        logger.error("Research task %s failed (%s)", task.id, type(exc).__name__)
        message = ("上下文仍超出模型上限，请新建会话或缩短输入" if is_context_overflow(exc)
                   else "研搜任务失败，请检查模型连接和服务日志")
        task.settle("failed", message)
    finally:
        session.touched_at = monotonic()
        task.before = None
        service.history.save(task.turn(), context=context)

async def research(service: TaskService, task: ResearchTask, session: Session) -> str:
    compacted = task.model_config is not None and await maybe_compact(service, task, session, task.model_config)
    previous = [name for name in session.files if name not in task.attachments]
    message = turn_message(task.question, task.attachments, previous)
    if service.settings.services["web"] and (rulebook := await rulebook_context(task, session.evidence)):
        message += "\n\n" + rulebook
    if task.edited:
        message = "上一条问题已修改，以本次问题为准。仅复用符合本次要求的已完成操作和证据。\n" + message
    # Keep the research step budget after adding a pair of model middleware nodes per loop.
    config = {"configurable": {"thread_id": session.id}, "recursion_limit": 105}
    current = {"role": "user", "content": message}
    messages = [current]
    if session.checkpoint_id:
        config["configurable"]["checkpoint_id"] = session.checkpoint_id
    else:
        # A previous process may have stopped before committing a checkpoint for this turn.
        if not compacted:
            await service.checkpointer.adelete_thread(session.id)
        messages = [*session.legacy_messages, *messages]
    redact = partial(redact_event_text, sensitive=event_secrets(
        service.settings, task.model_config.api_key if task.model_config else "",
    ))
    stream_draft = os.getenv("STREAM_DRAFT", "1").strip() == "1"
    retried = False
    reviewed_lookups = 0
    while True:
        draft = DraftStream(task) if stream_draft else None
        try:
            agent = service.agent_for(task.model, task.model_config)
            result = await stream_research(agent, task, messages, config, draft, redact)
        except Exception as exc:
            if retried or task.model_config is None or not is_context_overflow(exc):
                raise
            retried = True
            if draft:
                draft.discard()
            await force_compact(service, task, session, task.model_config)
            config["configurable"].pop("checkpoint_id", None)
            messages = [*session.legacy_messages, current]
            continue
        lookups = task.web_queries + task.web_reads
        budget_remaining = asyncio.get_running_loop().time() < task.web_deadline and (
            task.web_queries < MAX_WEB_QUERIES or task.web_reads < MAX_WEB_READS
        )
        if not result.lstrip().startswith(INCOMPLETE_RESEARCH) or lookups <= reviewed_lookups or not budget_remaining:
            return result
        reviewed_lookups = lookups
        if draft:
            draft.discard()
        task.publish("running", "关键证据尚未核实，正在针对缺口补查官方来源")
        config["configurable"].pop("checkpoint_id", None)
        messages = [{"role": "user", "content": (
            "继续本轮研究。请就上条发现的关键证据缺口委派网页专家，先用已有证据编号查阅相关原文，"
            "需要新来源时再按发布机构、版本、文件名或条款定向补查。核实后再生成研报。"
        )}]


async def stream_research(agent, task: ResearchTask, messages, config, draft: DraftStream | None, redact) -> str:
    result = ""
    counted_messages: set[str] = set()
    thought_messages: set[str] = set()
    pending_tools: dict[tuple, tuple[str, str, float]] = {}
    modes = ["updates", "values", "messages"] if draft else ["updates", "values"]
    async for part in agent.astream(
        {"messages": messages}, config=config, stream_mode=modes, subgraphs=True, version="v2",
    ):
        if part["type"] == "messages" and draft and part["ns"] == ():
            chunk, metadata = part["data"]
            if isinstance(chunk, AIMessageChunk) and metadata.get("langgraph_node") == "model":
                record_think(task, chunk, thought_messages)
                draft.offer(chunk)
        elif part["type"] == "updates":
            record_updates(task, part["data"], part["ns"], counted_messages, thought_messages, pending_tools, redact)
        elif part["type"] == "values" and not part["ns"]:
            output = part["data"].get("messages", [])
            if output and isinstance(output[-1], AIMessage):
                if draft and output[-1].tool_calls:
                    draft.discard()
                result = output[-1].text
    return result


def event_secrets(settings: Settings, model_key: str = "") -> re.Pattern:
    configured = (settings.app_token, settings.deepseek_key, settings.mineru_token,
                  settings.tavily_key, settings.ragflow_key, settings.mysql_password, model_key)
    values = {value for value in (*configured, *dotenv_values(ROOT / ".env").values()) if value}
    return re.compile("|".join(
        re.escape(value) if len(value) >= 4 else rf"(?<!\w){re.escape(value)}(?!\w)"
        for value in sorted(values, key=len, reverse=True)
    ) or r"(?!)")


def url_summary(match: re.Match) -> str:
    try:
        url = urlsplit(match[0])
        if url.hostname:
            return f"{url.scheme}://{url.hostname}"
    except ValueError:
        pass
    return "[链接]"


def redact_event_text(text: str, *, sensitive: re.Pattern) -> str:
    text = URL.sub(url_summary, text)
    text = SECRETS.sub("[密钥]", sensitive.sub("[密钥]", text))
    text = ABSOLUTE_PATH.sub("[路径]", text)
    return " ".join(text.split())


def tool_args(name: str, args: dict, redact) -> str:
    details = ["表：monthly_sales"] if name == "lookup_monthly_sales" else []
    for key, label in TOOL_FIELDS.get(name, {}).items():
        value = args.get(key)
        if isinstance(value, str) and value:
            safe = "[无效月份]" if key.endswith("_month") and not MONTH.fullmatch(value) else redact(value)
            details.append(f"{label}：{safe}")
    if name in TOOL_FIELDS and isinstance(args.get("url"), str) and (url := URL.fullmatch(args["url"])):
        details.append(f"来源：{redact(url_summary(url))}")
    return " · ".join(details)[:200]


def record_tool_calls(task: ResearchTask, item: AIMessage, namespace: tuple, pending: dict, redact):
    for call in item.tool_calls:
        key = (namespace, call["id"])
        if key in pending:
            continue
        name = call["name"]
        tool = redact(name)[:80]
        expert = call["args"].get("subagent_type")
        label = expert if name == "task" and isinstance(expert, str) and expert in EXPERTS else tool
        pending[key] = (tool, label, monotonic())
        args = tool_args(name, call["args"], redact)
        progress = TOOL_PROGRESS.get(label)
        message = {"search_web": "正在检索公开资料", "read_web_source": "正在查阅网页原文"}.get(tool)
        task.publish("tool", message or f"正在调用 {label}", tool=tool,
                     **({"args": args} if args else {}), **({"progress": progress} if progress else {}))


def web_progress(item: ToolMessage, redact) -> tuple[str, str]:
    try:
        results = json.loads(item.text)
    except ValueError:
        results = None
    if item.name == "read_web_source":
        if isinstance(results, dict) and results.get("original_excerpt"):
            host = urlsplit(results["url"]).hostname
            return f"已查阅网页原文 · {redact(host)}", "已取得原文片段，接下来核对关键问题。"
        return "本次未取得网页原文", ""
    sources = {result["citation"] for result in results if isinstance(result, dict) and result.get("citation")} \
        if isinstance(results, list) else set()
    if sources:
        return f"网页检索完成 · {len(sources)} 条来源", f"我找到 {len(sources)} 条可引用来源。接下来核对口径。"
    return "本次未取得网页证据", "我还没找到可引用的公开资料。" if isinstance(results, list) else ""


def record_tool_result(task: ResearchTask, item: ToolMessage, namespace: tuple, pending: dict, redact):
    if call := pending.pop((namespace, item.tool_call_id), None):
        tool, label, started = call
        duration_ms = round((monotonic() - started) * 1000)
        if tool in {"search_web", "read_web_source"}:
            message, progress = web_progress(item, redact)
        else:
            message, progress = f"已收到 {label} 的结果", ""
        task.publish("tool_result", message, tool=tool, duration_ms=duration_ms,
                     **({"progress": progress} if progress else {}))
        if tool == "task" and item.status == "success" and (finding := redact(item.text)):
            if label == "web-research":
                task.web_finding = finding[:350]
            task.publish("finding", finding[:160], tool=tool)


def record_think(task: ResearchTask, item: AIMessage, thought_messages: set[str]):
    if item.additional_kwargs.get("reasoning_content") and item.id not in thought_messages:
        if item.id:
            thought_messages.add(item.id)
        task.publish("think", "深度思考 · 梳理证据与核对方向")


def record_updates(task: ResearchTask, updates: dict, namespace: tuple, counted_messages: set[str],
                   thought_messages: set[str], pending: dict, redact):
    for update in updates.values():
        if not isinstance(update, dict):
            continue
        for item in update.get("messages", []):
            if isinstance(item, ToolMessage):
                record_tool_result(task, item, namespace, pending, redact)
            if not isinstance(item, AIMessage) or item.id in counted_messages:
                continue
            if item.usage_metadata:
                task.add_model_usage(item.id, item.usage_metadata)
            if item.id:
                counted_messages.add(item.id)
            record_think(task, item, thought_messages)
            record_tool_calls(task, item, namespace, pending, redact)
