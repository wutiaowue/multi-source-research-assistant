from langchain.agents.middleware import wrap_model_call
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from ...config import Settings
from ...services.context import current_task
from ...tools.tavily import MAX_WEB_QUERIES, web_tool
from ..prompts import WEB_INSTRUCTIONS, WEB_SUMMARY, expert_prompt


@wrap_model_call
async def finish_web_lookup(request, handler):
    task = current_task.get(None)
    if task and task.web_queries >= MAX_WEB_QUERIES:
        results = [m.text for m in request.messages if isinstance(m, ToolMessage) and m.name == "search_web"]
        questions = [m.text for m in request.messages if isinstance(m, HumanMessage)]
        request = request.override(
            tools=[], system_message=SystemMessage(content=WEB_SUMMARY),
            messages=[HumanMessage(content="\n\n".join(questions + results))],
        )
    return await handler(request)


def web_expert(settings: Settings):
    description = "使用 Tavily 查找外部公开资料"
    return {
        "name": "web-research",
        "description": description,
        "tools": [web_tool(settings)],
        "middleware": [finish_web_lookup],
        "system_prompt": expert_prompt(description, WEB_INSTRUCTIONS),
    }
