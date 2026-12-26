import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from copy import deepcopy
from pathlib import Path
from time import monotonic

import aiosqlite
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from ..agent.llm import create_llm
from ..agent.main_agent import build_agent
from ..config import Settings
from ..history import TaskHistory
from ..models import ModelConfig, ModelRegistry
from .research_runner import execute
from .session_state import IDLE_SESSION_SECONDS, SESSION_SWEEP_SECONDS, RecalledFiles, restore_session, session_context
from .state import FINAL_STATES, ResearchTask, Session

logger = logging.getLogger(__name__)
MAX_RUNNING_TASKS = 2
MAX_PENDING_TASKS = 10


class TaskService:
    def __init__(self, data_dir: Path, settings: Settings, agent_factory):
        self.data_dir = data_dir
        self.settings = settings
        self.agent_factory = agent_factory
        self.models = ModelRegistry(data_dir / "models.json", settings.default_model)
        self._agents: dict[str, tuple[ModelConfig, object]] = {}
        self.checkpointer: AsyncSqliteSaver
        self.sessions: dict[str, Session] = {}
        self.tasks: dict[str, ResearchTask] = {}
        self.recalled_files: dict[str, RecalledFiles] = {}
        self.workers: set[asyncio.Task] = set()
        self.slots = asyncio.Semaphore(MAX_RUNNING_TASKS)
        self.submissions = 0
        self.history = TaskHistory(data_dir / "history.sqlite3")
        self.stopping = False

    @asynccontextmanager
    async def lifespan(self):
        self.history.start()
        self.stopping = False
        self.models.load()
        self._agents.clear()
        async with aiosqlite.connect(self.data_dir / "checkpoints.sqlite3") as connection:
            self.checkpointer = AsyncSqliteSaver(connection, serde=JsonPlusSerializer(allowed_msgpack_modules=None))
            await self.checkpointer.setup()
            sweeper = asyncio.create_task(self.sweep_sessions())
            try:
                yield
            finally:
                sweeper.cancel()
                with suppress(asyncio.CancelledError):
                    await sweeper
                await self.stop()

    async def sweep_sessions(self):
        while True:
            await asyncio.sleep(SESSION_SWEEP_SECONDS)
            self.reap_idle(monotonic())

    def reap_idle(self, now: float):
        for session_id, session in list(self.sessions.items()):
            if now - session.touched_at >= IDLE_SESSION_SECONDS and not self.busy(session_id):
                del self.sessions[session_id]
        for task_id, recalled in list(self.recalled_files.items()):
            if recalled.expires_at <= now:
                del self.recalled_files[task_id]

    def find_session(self, session_id: str) -> Session | None:
        return self.sessions.get(session_id) or restore_session(self.history, self.data_dir, session_id)

    def get_recalled_files(self, task_id: str | None) -> dict[str, Path]:
        recalled = self.recalled_files.get(task_id)
        return recalled.files if recalled and recalled.expires_at > monotonic() else {}

    async def latest_checkpoint(self, session_id: str) -> str | None:
        checkpoint = await self.checkpointer.aget_tuple({"configurable": {"thread_id": session_id}})
        return checkpoint.config["configurable"]["checkpoint_id"] if checkpoint else None

    def prepare_agent(self, model_id: str | None = None) -> ModelConfig:
        config = self.models.models[model_id or self.models.default]
        self.agent_for(config.id, config)
        return config

    def agent_for(self, model_id: str, config: ModelConfig | None = None):
        config = config or self.models.models[model_id]
        cached = self._agents.get(model_id)
        if cached and cached[0] == config:
            return cached[1]
        if self.agent_factory is build_agent:
            agent = build_agent(self.settings, self.checkpointer, model=create_llm(self.settings, model=config))
        else:
            agent = self.agent_factory(self.settings, self.checkpointer)
        if self.models.models.get(model_id) == config:
            self._agents[model_id] = (config, agent)
        return agent

    def invalidate_model(self, model_id: str | None):
        if model_id is not None:
            self._agents.pop(model_id, None)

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
        checkpoint_id = session.checkpoint_id
        if replacing:
            running = replacing.state == "running"
            await self.cancel(replacing)
            if running:
                checkpoint_id = await self.latest_checkpoint(session.id) or session.checkpoint_id
            task.edited = True
        next_session = Session(
            session.id, current=task.id, files=session.files | incoming,
            evidence=deepcopy(session.evidence), checkpoint_id=checkpoint_id, legacy_messages=session.legacy_messages,
            compact_summary=session.compact_summary, compacted_at=session.compacted_at,
            compact_tail=session.compact_tail,
        )
        task.attachments = list(incoming)
        task.publish("queued", "任务已提交")
        context = None
        if replacing and session.compacted_at == replacing.id:
            # The thread reset already happened. Keep its boundary when replacing the running turn.
            task.events.extend({key: value for key, value in event.items() if key != "usage_before_reset"}
                               for event in replacing.events if event["kind"] == "compact"
                               and ("usage_before_reset" not in event or "tail_turns" in event))
            task.waiting_for_usage = True
            next_session.compacted_at = task.id
            context = {**session_context(next_session), "checkpoint_id": session.checkpoint_id}
        self.history.save(task.turn(), replaces=replacing.id if replacing else None,
                          index_uploads=True, context=context)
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
            await execute(self, task, session)

    async def recall(self, task: ResearchTask, session: Session):
        before = task.before
        await self.cancel(task)
        rewound_compaction = session.compacted_at == task.id
        self.history.remove(task.id, context=session_context(before) if before and rewound_compaction else None)
        if task.attachments:
            self.recalled_files[task.id] = RecalledFiles(
                session.id, monotonic() + IDLE_SESSION_SECONDS,
                {name: session.files[name] for name in task.attachments},
            )
        if not before or not before.checkpoint_id:
            await self.checkpointer.adelete_thread(session.id)
        if before and before.current and not rewound_compaction:
            before.touched_at = monotonic()
            self.sessions[session.id] = before
        else:
            self.sessions.pop(session.id)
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

    async def delete_conversation(self, session_id: str) -> bool:
        if not self.history.delete_conversation(session_id):
            return False
        self.sessions.pop(session_id, None)
        for task_id in [key for key, task in self.tasks.items() if task.session_id == session_id]:
            del self.tasks[task_id]
        for task_id in [key for key, item in self.recalled_files.items() if item.session_id == session_id]:
            del self.recalled_files[task_id]
        await self.checkpointer.adelete_thread(session_id)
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
            if not task.compacting:
                task.settle("cancelled", "任务已取消")
                self.history.save(task.turn())
            task.worker.cancel()
            await asyncio.gather(task.worker, return_exceptions=True)
