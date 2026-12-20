from ...config import Settings
from ...tools.mysql import database_tool
from ..prompts import DATABASE_INSTRUCTIONS, expert_prompt


def database_expert(settings: Settings):
    description = "从业务数据库提取结构化月度销量并保留统计口径"
    return {
        "name": "database-research",
        "description": description,
        "tools": [database_tool(settings)],
        "system_prompt": expert_prompt(description, DATABASE_INSTRUCTIONS),
    }
