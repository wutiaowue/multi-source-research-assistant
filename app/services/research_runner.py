from __future__ import annotations

import asyncio
import logging
from time import monotonic
from typing import TYPE_CHECKING

from langchain_core.messages import AIMessage

from ..agent.prompts import turn_message, unavailable_sources
from .context import task_context
from .reports import deliver_report
from .session_state import session_context
from .state import ResearchTask, Session

if TYPE_CHECKING:
    from .tasks import TaskService

logger = logging.getLogger(__name__)


async def execute(service: TaskService, task: ResearchTask, session: Session):
    task.state = "running"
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
            await deliver_report(task, result, session.evidence, service.settings.public_base_url, service.data_dir)
            session.checkpoint_id = checkpoint_id
            if checkpoint_id:
                session.legacy_messages = []
            context = session_context(session)
    except asyncio.CancelledError:
        if service.stopping:
            task.settle("failed", "服务已停止，任务中断。")
        else:
            task.settle("cancelled", "任务已取消")
        raise
    except TimeoutError:
        task.settle("failed", "任务超过执行时限")
    except Exception:
        logger.exception("Research task %s failed", task.id)
        task.settle("failed", "研搜任务失败，请检查模型连接和服务日志")
    finally:
        session.touched_at = monotonic()
        task.before = None
        service.history.save(task.turn(), context=context)

async def research(service: TaskService, task: ResearchTask, session: Session) -> str:
    previous = [name for name in session.files if name not in task.attachments]
    message = turn_message(task.question, task.attachments, previous)
    if task.edited:
        message = "上一条问题已修改，以本次问题为准。仅复用符合本次要求的已完成操作和证据。\n" + message
    config = {"configurable": {"thread_id": session.id}, "recursion_limit": 65}
    messages = [{"role": "user", "content": message}]
    if session.checkpoint_id:
        config["configurable"]["checkpoint_id"] = session.checkpoint_id
    else:
        # A previous process may have stopped before committing a checkpoint for this turn.
        await service.checkpointer.adelete_thread(session.id)
        messages = [*session.legacy_messages, *messages]
    result = ""
    counted_messages: set[str] = set()
    async for part in service.agent.astream(
        {"messages": messages},
        config=config, stream_mode=["updates", "values"], subgraphs=True, version="v2",
    ):
        if part["type"] == "updates":
            record_updates(task, part["data"], counted_messages)
        if part["type"] == "values" and not part["ns"]:
            messages = part["data"].get("messages", [])
            if messages and isinstance(messages[-1], AIMessage):
                result = messages[-1].text
    return result


def record_updates(task: ResearchTask, updates: dict, counted_messages: set[str]):
    for node, update in updates.items():
        if not isinstance(update, dict):
            continue
        for item in update.get("messages", []):
            if isinstance(item, AIMessage) and item.usage_metadata and item.id not in counted_messages:
                if item.id:
                    counted_messages.add(item.id)
                for field in ("input_tokens", "output_tokens"):
                    task.usage[field] = task.usage.get(field, 0) + item.usage_metadata[field]
            for call in getattr(item, "tool_calls", []):
                label = call["args"].get("subagent_type") if call["name"] == "task" else call["name"]
                task.publish("tool", f"正在调用 {label or call['name']}")
        if node == "tools":
            task.publish("tool_result", "已收到工具结果")
