from deepagents.middleware.summarization import SUMMARIZATION_EVENT_KEY
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, RemoveMessage, ToolMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from ..config import Settings
from ..context_budget import estimate_tokens, resolve_threshold, retain_budget
from .context import current_task
from .context_compact import MARKER, excerpt, summarize
from .state import ResearchTask

SUMMARY_MARK = "research_compaction"


def message_tokens(message: BaseMessage) -> int:
    calls = message.tool_calls if isinstance(message, AIMessage) else []
    return estimate_tokens(message.text) + (estimate_tokens(str(calls)) if calls else 0)


def group_start(messages: list[BaseMessage], end: int) -> int:
    start = end - 1
    while start > 0 and isinstance(messages[start], ToolMessage):
        start -= 1
    return start


def split_context(messages: list[BaseMessage], budget: int) -> tuple[list[BaseMessage], list[BaseMessage]]:
    # Keep the user question and the most recent tool exchange, including any pending calls.
    question = next((i for i in reversed(range(len(messages))) if isinstance(messages[i], HumanMessage)
                     and not messages[i].additional_kwargs.get(SUMMARY_MARK)), None)
    if question is None:
        return [], messages

    end = len(messages)
    minimum = max(question, group_start(messages, end))
    if minimum > question and isinstance(messages[minimum - 1], ToolMessage):
        minimum = group_start(messages, minimum)
    start = minimum
    tokens = sum(message_tokens(message) for message in messages[start:])
    if question < start:
        tokens += message_tokens(messages[question])
    while start:
        earlier = group_start(messages, start)
        cost = sum(message_tokens(messages[i]) for i in range(earlier, start) if i != question)
        if tokens + cost > budget:
            break
        start = earlier
        tokens += cost
    if not any(i != question for i in range(start)):
        start = minimum

    removed = [message for i, message in enumerate(messages[:start]) if i != question]
    kept = ([messages[question]] if question < start else []) + messages[start:]
    if sum(map(message_tokens, kept)) > budget:
        # A single large result can otherwise fill the window. Preserve its protocol fields and citations.
        limit = max(200, min(2000, budget // 2))
        for i, item in enumerate(kept):
            if not isinstance(item, ToolMessage) or not isinstance(item.content, str) or len(item.text) <= limit + 100:
                continue
            head = excerpt(item.text, limit)
            markers = " ".join(list(dict.fromkeys(MARKER.findall(item.text)))[:20])
            kept[i] = item.model_copy(update={"content": f"{head}\n［工具结果已节选］{markers}"})
            removed.append(item)
    return removed, kept


class LiveCompactionMiddleware(AgentMiddleware):
    def __init__(self, settings: Settings, *, root: bool):
        self.settings = settings
        self.root = root

    async def aafter_model(self, state, runtime):
        task = current_task.get(None)
        latest = state["messages"][-1]
        if task and isinstance(latest, AIMessage) and latest.id and latest.usage_metadata:
            # The next graph node need not wait for the WebSocket stream consumer to account for the call.
            task.add_model_usage(latest.id, latest.usage_metadata)
        return await self._compact(state["messages"], task)

    async def abefore_model(self, state, runtime):
        return await self._compact(state["messages"], current_task.get(None))

    def _due(self, task: ResearchTask, threshold: int) -> bool:
        used = task.history_context_tokens + task.total_usage - task.context_usage_offset
        return used >= threshold or (self.root and task.root_compaction_pending)

    async def _compact(self, messages: list[BaseMessage], task: ResearchTask | None):
        if task is None or task.model_config is None or not messages:
            return None
        cfg = task.model_config
        threshold = resolve_threshold(cfg)
        if not self._due(task, threshold):
            return None

        async with task.compaction_lock:
            if not self._due(task, threshold):
                return None
            removed, kept = split_context(messages, retain_budget(cfg))
            original_tokens = sum(map(message_tokens, messages))
            kept_tokens = sum(map(message_tokens, kept))
            if not removed or original_tokens <= kept_tokens + 32:
                return None

            task.publish("running", "已达上下文压缩阈值，正在整理本轮前情")
            task.compacting = True
            try:
                notes = [(item.type, "", excerpt(item.text, 1000)) for item in removed]
                summary = await summarize(self.settings, task, cfg, notes, "")
            finally:
                task.compacting = False

            recap = HumanMessage(content="【本轮上下文已压缩】\n" + summary,
                                 additional_kwargs={SUMMARY_MARK: True})
            if message_tokens(recap) + kept_tokens >= original_tokens:
                return None

            task.history_context_tokens = 0
            task.context_usage_offset = task.total_usage
            task.root_compaction_pending = not self.root
            task.publish("compact", "本轮上下文已压缩，继续当前研究。",
                         baseline_tokens=kept_tokens + message_tokens(recap),
                         usage_before_reset=task.context_usage_offset, summary_chars=len(summary),
                         summary_tokens=estimate_tokens(summary))
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), recap, *kept], SUMMARIZATION_EVENT_KEY: None}
