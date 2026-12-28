from langchain.agents.middleware import wrap_model_call
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from ...config import Settings
from ...services.context import current_task
from ...tools.tavily import MAX_WEB_QUERIES, MAX_WEB_READS, web_source_tool, web_tool
from ..prompts import WEB_INSTRUCTIONS, WEB_SUMMARY, expert_prompt


@wrap_model_call
async def finish_web_lookup(request, handler):
    task = current_task.get(None)
    if not task:
        return await handler(request)
    limits = {"search_web": task.web_queries >= MAX_WEB_QUERIES, "read_web_source": task.web_reads >= MAX_WEB_READS}
    tools = [item for item in request.tools if not limits.get(item.name)]
    if request.tools and not tools:
        results = [m.text for m in request.messages if isinstance(m, ToolMessage) and m.name in limits]
        questions = [m.text for m in request.messages if isinstance(m, HumanMessage)]
        request = request.override(
            tools=[], system_message=SystemMessage(content=WEB_SUMMARY),
            messages=[HumanMessage(content="\n\n".join(questions + results))],
        )
    elif len(tools) != len(request.tools):
        request = request.override(tools=tools)
    return await handler(request)


def web_expert(settings: Settings):
    description = "使用 Tavily 查找外部公开资料并查阅原文"
    return {
        "name": "web-research",
        "description": description,
        "tools": [web_tool(settings), web_source_tool(settings)],
        "middleware": [finish_web_lookup],
        "system_prompt": expert_prompt(description, WEB_INSTRUCTIONS),
    }
