import asyncio

from langchain.agents.middleware import ModelResponse, wrap_model_call
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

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
    tools = [item for item in request.tools if item.name in limits and not limits[item.name]]
    loop = asyncio.get_running_loop()
    if tools and loop.time() < task.web_deadline:
        lookup = asyncio.timeout_at(task.web_deadline)
        try:
            async with lookup:
                return await handler(request.override(tools=tools))
        except TimeoutError:
            if not lookup.expired():
                raise

    results = [m.text for m in request.messages if isinstance(m, ToolMessage) and m.name in limits]
    if loop.time() >= task.web_deadline:
        if not results:
            return ModelResponse(result=[AIMessage(content=(
                "网页查找阶段已结束。请根据本轮此前已取得的证据回答，只说明用户问题仍有的关键缺口。"
            ))])
        task.publish("running", "网页查找阶段已结束，正在用已取得的证据核对结论和缺口")
    questions = [m.text for m in request.messages if isinstance(m, HumanMessage)]
    return await handler(request.override(
        tools=[], system_message=SystemMessage(content=WEB_SUMMARY),
        messages=[HumanMessage(content="\n\n".join(questions + results))],
    ))


def web_expert(settings: Settings):
    description = "使用 Tavily 查找外部公开资料并查阅原文"
    return {
        "name": "web-research",
        "description": description,
        "tools": [web_tool(settings), web_source_tool(settings)],
        "middleware": [finish_web_lookup],
        "system_prompt": expert_prompt(description, WEB_INSTRUCTIONS),
    }
