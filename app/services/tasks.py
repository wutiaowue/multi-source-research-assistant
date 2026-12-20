import asyncio
import logging
from pathlib import Path

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from ..agent.prompts import turn_message, unavailable_sources
from ..config import Settings
from ..history import TaskHistory
from .context import task_context
from .reports import deliver_report
from .state import FINAL_STATES, ResearchTask, Session

logger = logging.getLogger(__name__)


class TaskService:
    def __init__(self, data_dir: Path, settings: Settings, agent_factory):
        self.data_dir = data_dir
        self.settings = settings
        self.agent_factory = agent_factory
        self.agent = None
        self.sessions: dict[str, Session] = {}
        self.tasks: dict[str, ResearchTask] = {}
        self.history = TaskHistory(data_dir / "history.sqlite3")
        self.stopping = False

    def prepare_agent(self):
        if self.agent is None:
            self.agent = self.agent_factory(self.settings, InMemorySaver())

    def snapshot(self, task_id: str):
        task = self.tasks.get(task_id)
        return task.snapshot() if task else self.history.get(task_id)

    async def stop(self):
        self.stopping = True
        pending = [task.worker for task in self.tasks.values() if task.worker and not task.worker.done()]
        for worker in pending:
            worker.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in self.tasks.values():
            if task.state not in FINAL_STATES:
                task.settle("failed", "服务已停止，任务中断。")
                self.history.save(task.turn())

    async def cancel(self, task: ResearchTask):
        if task.state not in FINAL_STATES:
            task.settle("cancelled", "任务已取消")
            self.history.save(task.turn())
            task.worker.cancel()
            await asyncio.gather(task.worker, return_exceptions=True)

    async def execute(self, task: ResearchTask, session: Session, base_url: str):
        task.state = "running"
        missing = unavailable_sources(self.settings)
        notice = f"。{missing}不可用，无法补充这些来源的证据。" if missing else ""
        task.publish("running", "开始分析研究问题" + notice)
        try:
            self.history.save(task.turn())
            async with asyncio.timeout(300):
                with task_context(task, session):
                    result = await self.research(task, session)
                await deliver_report(task, result, session.evidence, base_url, self.data_dir)
        except asyncio.CancelledError:
            if self.stopping:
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
            self.history.save(task.turn())

    async def research(self, task: ResearchTask, session: Session) -> str:
        previous = [name for name in session.files if name not in task.attachments]
        message = turn_message(task.question, task.attachments, previous)
        config = {"configurable": {"thread_id": session.id}, "recursion_limit": 65}
        result = ""
        async for part in self.agent.astream(
            {"messages": [{"role": "user", "content": message}]},
            config=config, stream_mode=["updates", "values"], subgraphs=True, version="v2",
        ):
            if part["type"] == "updates":
                for node, update in part["data"].items():
                    if not isinstance(update, dict):
                        continue
                    for item in update.get("messages", []):
                        for call in getattr(item, "tool_calls", []):
                            label = call["args"].get("subagent_type") if call["name"] == "task" else call["name"]
                            task.publish("tool", f"正在调用 {label or call['name']}")
                    if node == "tools":
                        task.publish("tool_result", "已收到工具结果")
            if part["type"] == "values" and not part["ns"]:
                messages = part["data"].get("messages", [])
                if messages and isinstance(messages[-1], AIMessage):
                    result = messages[-1].text
        return result
