import json
import logging
import re

from langchain.agents.middleware import after_model
from langchain_core.messages import AIMessage

from ..data_scope import split_report_scope
from ..documents.reports import visible_length
from ..evidence import current_evidence
from ..services.context import current_task
from .prompts import CLARIFICATION, DIRECT_ANSWER, INCOMPLETE_RESEARCH, shorten_prompt, word_limit

logger = logging.getLogger(__name__)


def _length(body: str) -> int:
    resolved, _ = current_evidence.get().resolve(body)
    return visible_length(resolved)


def _fit_sentences(body: str, limit: int) -> str:
    """Keep complete statements and their inline citations, never slice Markdown links."""
    title, _, rest = body.partition("\n") if body.startswith("# ") else ("", "", body)
    parts = re.split(r"(?<=[。！？])\s*(?!\[\[)|\n+", rest.strip())
    kept = []
    remaining = limit - _length(title)
    for part in parts:
        size = _length(part)
        if size and size <= remaining:
            kept.append(part)
            remaining -= size
    if not kept:
        return body
    if title:
        kept.insert(0, title)
    fitted = "\n\n".join(kept)
    if any(marker not in fitted for marker in re.findall(r"\[\[[EM]\d+\]\]", body)):
        return body
    return fitted


async def shorten_report(model, task, draft: AIMessage, body: str, limit: int) -> tuple[str, AIMessage]:
    # The bare model has no tools. Keep the original scope data out of the rewrite.
    shorter, reply = body, draft
    for target in (max(1, limit * 3 // 5), max(1, limit // 3)):
        try:
            candidate = await model.ainvoke([
                ("system", shorten_prompt(target)),
                ("user", f"用户问题：{task.question}\n\n初稿：\n{body}"),
            ])
        except Exception:
            logger.warning("Report shortening failed for task %s", task.id)
            break
        text, _ = split_report_scope(candidate.text)
        if text.strip() and not candidate.tool_calls and _length(text) < _length(shorter):
            shorter, reply = text, candidate
        if _length(shorter) <= limit:
            break
        fitted = _fit_sentences(shorter, limit)
        if _length(fitted) <= limit:
            shorter = fitted
            task.publish("running", "已按篇幅限制保留完整短句")
            break
    return shorter, reply


def report_length_middleware(model):
    @after_model
    async def check_length(state, runtime):
        task = current_task.get(None)
        draft = state["messages"][-1]
        if task is None or not isinstance(draft, AIMessage) or draft.tool_calls:
            return None
        limit = word_limit(task.question)
        if not limit or draft.text.lstrip().startswith((DIRECT_ANSWER, CLARIFICATION, INCOMPLETE_RESEARCH)):
            return None

        body, rows = split_report_scope(draft.text)
        size = _length(body)
        if size <= limit:
            return None

        task.publish("running", f"正文共 {size} 字，正在压缩至 {limit} 字以内")
        shorter, reply = await shorten_report(model, task, draft, body, limit)
        if _length(shorter) > limit:
            task.publish("running", "未能在限字内保留完整证据，已保留较短的完整版本")
        if reply is draft and shorter == body:
            return None
        if rows is not None:
            shorter += f"\n\n```scope-check\n{json.dumps(rows, ensure_ascii=False)}\n```"
        return {"messages": [reply.model_copy(update={"id": draft.id, "content": shorter})]}

    return check_length
