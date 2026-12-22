import asyncio
import logging
from copy import deepcopy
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
MAX_RUNNING_TASKS = 2
MAX_PENDING_TASKS = 10


class TaskService:
    def __init__(self, data_dir: Path, settings: Settings, agent_factory):
        self.data_dir = data_dir
        self.settings = settings
        self.agent_factory = agent_factory
        self.agent = None
        self.checkpointer = InMemorySaver()
        self.sessions: dict[str, Session] = {}
        self.tasks: dict[str, ResearchTask] = {}
        self.recalled_files: dict[str, dict[str, Path]] = {}
        self.workers: set[asyncio.Task] = set()
        self.slots = asyncio.Semaphore(MAX_RUNNING_TASKS)
        self.submissions = 0
        self.history = TaskHistory(data_dir / "history.sqlite3")
        self.stopping = False

    def prepare_agent(self):
        if self.agent is None:
            self.agent = self.agent_factory(self.settings, self.checkpointer)

    def reserve_submission(self) -> bool:
        if self.stopping or self.submissions + len(self.workers) >= MAX_PENDING_TASKS:
            return False
        self.submissions += 1
        return True

    def release_submission(self):
        self.submissions -= 1

    async def start(self, task: ResearchTask, session: Session, incoming: dict[str, Path],
                    replacing: ResearchTask | None):
        # An edit inherits finished operations, but recall rewinds to before the first version.
        task.before = replacing.before if replacing else session
        if replacing:
            await self.cancel(replacing)
            task.edited = True
        next_session = Session(
            session.id, current=task.id, files=session.files | incoming,
            evidence=deepcopy(session.evidence), checkpoint_id=session.checkpoint_id,
        )
        task.attachments = list(incoming)
        task.publish("queued", "任务已提交")
        self.history.save(task.turn(), replaces=replacing.id if replacing else None, index_uploads=True)
        self.sessions[session.id] = next_session
        self.tasks[task.id] = task
        task.worker = asyncio.create_task(self.run_queued(task, next_session))
        self.workers.add(task.worker)
        task.worker.add_done_callback(lambda worker: self.finish_worker(task, worker))

    def finish_worker(self, task: ResearchTask, worker: asyncio.Task):
        self.workers.discard(worker)
        if not worker.cancelled() and (error := worker.exception()):
            logger.error("Could not finalize research task %s", task.id, exc_info=error)
            return
        if task.state in FINAL_STATES:
            self.tasks.pop(task.id, None)

    async def run_queued(self, task: ResearchTask, session: Session):
        async with self.slots:
            await self.execute(task, session)

    async def recall(self, task: ResearchTask, session: Session):
        before = task.before
        await self.cancel(task)
        self.history.remove(task.id)
        if task.attachments:
            self.recalled_files[task.id] = {name: session.files[name] for name in task.attachments}
        if before and before.current:
            self.sessions[session.id] = before
        else:
            self.sessions.pop(session.id)
        if not before or not before.checkpoint_id:
            self.checkpointer.delete_thread(session.id)
        self.tasks.pop(task.id, None)

    def snapshot(self, task_id: str):
        task = self.tasks.get(task_id)
        return task.snapshot() if task else self.history.get(task_id)

    def busy(self, session_id: str) -> bool:
        session = self.sessions.get(session_id)
        if not session:
            return False
        task = self.tasks.get(session.current)
        return session.changing or bool(
            task and (task.state not in FINAL_STATES or (task.worker and not task.worker.done()))
        )

    def delete_conversation(self, session_id: str) -> bool:
        if not self.history.delete_conversation(session_id):
            return False
        self.sessions.pop(session_id, None)
        for task_id in [key for key, task in self.tasks.items() if task.session_id == session_id]:
            del self.tasks[task_id]
        self.checkpointer.delete_thread(session_id)
        return True

    async def stop(self):
        self.stopping = True
        pending = list(self.workers)
        for worker in pending:
            worker.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in list(self.tasks.values()):
            if task.state not in FINAL_STATES:
                task.settle("failed", "服务已停止，任务中断。")
                self.history.save(task.turn())
                self.tasks.pop(task.id, None)

    async def cancel(self, task: ResearchTask):
        if task.state not in FINAL_STATES:
            task.settle("cancelled", "任务已取消")
            self.history.save(task.turn())
            task.worker.cancel()
            await asyncio.gather(task.worker, return_exceptions=True)

    async def execute(self, task: ResearchTask, session: Session):
        task.state = "running"
        missing = unavailable_sources(self.settings)
        notice = f"。{missing}不可用，无法补充这些来源的证据。" if missing else ""
        task.publish("running", "开始分析研究问题" + notice)
        try:
            self.history.save(task.turn())
            async with asyncio.timeout(300):
                with task_context(task, session):
                    result = await self.research(task, session)
                await deliver_report(task, result, session.evidence, self.settings.public_base_url, self.data_dir)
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
            checkpoint = self.checkpointer.get_tuple({"configurable": {"thread_id": session.id}})
            if checkpoint:
                session.checkpoint_id = checkpoint.config["configurable"]["checkpoint_id"]
            task.before = None
            self.history.save(task.turn())

    async def research(self, task: ResearchTask, session: Session) -> str:
        previous = [name for name in session.files if name not in task.attachments]
        message = turn_message(task.question, task.attachments, previous)
        if task.edited:
            message = "上一条问题已修改，以本次问题为准。仅复用符合本次要求的已完成操作和证据。\n" + message
        config = {"configurable": {"thread_id": session.id}, "recursion_limit": 65}
        if session.checkpoint_id:
            config["configurable"]["checkpoint_id"] = session.checkpoint_id
        result = ""
        counted_messages: set[str] = set()
        async for part in self.agent.astream(
            {"messages": [{"role": "user", "content": message}]},
            config=config, stream_mode=["updates", "values"], subgraphs=True, version="v2",
        ):
            if part["type"] == "updates":
                for node, update in part["data"].items():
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
            if part["type"] == "values" and not part["ns"]:
                messages = part["data"].get("messages", [])
                if messages and isinstance(messages[-1], AIMessage):
                    result = messages[-1].text
        return result
