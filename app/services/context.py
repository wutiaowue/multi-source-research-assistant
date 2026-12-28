import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from ..evidence import current_evidence
from .state import ResearchTask, Session

attachments: ContextVar[dict[str, Path]] = ContextVar("attachments")
current_task: ContextVar[ResearchTask] = ContextVar("current_task")
query_cache: ContextVar[dict[tuple, asyncio.Task]] = ContextVar("query_cache")


@contextmanager
def task_context(task: ResearchTask, session: Session):
    files_token = attachments.set(dict(session.files))
    task_token = current_task.set(task)
    evidence_token = current_evidence.set(session.evidence)
    cache_token = query_cache.set({})
    try:
        yield
    finally:
        query_cache.reset(cache_token)
        current_evidence.reset(evidence_token)
        current_task.reset(task_token)
        attachments.reset(files_token)


async def cached_query(key: tuple, query, *args, deadline: float | None = None, **kwargs):
    """Share in-flight I/O within one turn, without retaining a failed result."""
    async def fetch():
        async with asyncio.timeout_at(deadline):
            return await asyncio.to_thread(query, *args, **kwargs)

    cache = query_cache.get()
    if key not in cache:
        cache[key] = asyncio.create_task(fetch())
    pending = cache[key]
    try:
        return await pending
    except (Exception, asyncio.CancelledError):
        if cache.get(key) is pending:
            del cache[key]
        raise


def evidence_gap(message: str) -> str:
    current_task.get().publish("tool_result", message)
    return message
