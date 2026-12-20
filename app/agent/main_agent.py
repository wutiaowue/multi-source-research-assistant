from deepagents import create_deep_agent
from langchain.agents.middleware import TodoListMiddleware

from ..config import Settings
from ..tools.attachments import attachment_tool
from .length import report_length_middleware
from .llm import create_llm
from .prompts import main_prompt
from .subagents.database import database_expert
from .subagents.knowledge import knowledge_expert
from .subagents.web import web_expert


def build_agent(settings: Settings, checkpointer, *, model=None):
    if model is None:
        model = create_llm(settings)

    services = settings.services
    experts = {"web": web_expert, "database": database_expert, "knowledge": knowledge_expert}
    return create_deep_agent(
        model=model,
        tools=[attachment_tool(settings)],
        checkpointer=checkpointer,
        middleware=[TodoListMiddleware(), report_length_middleware(model)],
        subagents=[build(settings) for key, build in experts.items() if services[key]],
        system_prompt=main_prompt(settings),
    )
