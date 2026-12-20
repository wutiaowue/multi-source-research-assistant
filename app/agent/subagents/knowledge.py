from ...config import Settings
from ...tools.ragflow import knowledge_tool
from ..prompts import KNOWLEDGE_INSTRUCTIONS, expert_prompt


def knowledge_expert(settings: Settings):
    description = "查询已配置的 RAGFlow 知识库及文档出处"
    return {
        "name": "knowledge-research",
        "description": description,
        "tools": [knowledge_tool(settings)],
        "system_prompt": expert_prompt(description, KNOWLEDGE_INSTRUCTIONS),
    }
