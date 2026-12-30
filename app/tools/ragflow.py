import json
import logging

import requests
from langchain_core.tools import tool
from ragflow_sdk import RAGFlow

from ..config import Settings
from ..evidence import current_evidence
from ..services.context import cached_query, evidence_gap
from .queries import neutral_query

logger = logging.getLogger(__name__)


class TimedRAGFlow(RAGFlow):
    def get(self, path, params=None, json=None):
        return requests.get(
            self.api_url + path, params=params, json=json, headers=self.authorization_header, timeout=25,
        )

    def post(self, path, json=None, stream=False, files=None):
        return requests.post(
            self.api_url + path, json=json, stream=stream, files=files,
            headers=self.authorization_header, timeout=30,
        )


def knowledge_tool(settings: Settings):
    def ask_knowledge(question: str) -> dict:
        client = TimedRAGFlow(api_key=settings.ragflow_key, base_url=settings.ragflow_url)
        chats = client.list_chats(id=settings.ragflow_chat_id or None)
        if not chats:
            return {"error": "未找到可用的 RAGFlow 聊天助手。"}
        response = client.post("/chat/completions", json={
            "chat_id": chats[0].id,
            "messages": [{"role": "user", "content": question}],
            "store_history_messages": False,
            "stream": False,
        })
        response.raise_for_status()
        result = response.json()
        if result["code"] != 0:
            raise RuntimeError(f"RAGFlow chat completion failed (code {result['code']})")
        data = result["data"]
        return {"answer": data["answer"], "references": data.get("reference")}

    @tool
    async def search_knowledge(question: str) -> str:
        """向 RAGFlow 知识库查询内部制度、定义、口径或历史资料。"""
        question = neutral_query(question)
        if not question:
            return evidence_gap("请提供待查的文档、主题或指标。")
        try:
            result = await cached_query(("knowledge", question.casefold()), ask_knowledge, question)
            if "error" in result:
                return evidence_gap(result["error"])
            references = result.get("references")
            chunks = references.get("chunks") if isinstance(references, dict) else references
            if isinstance(chunks, list):
                for chunk in chunks:
                    excerpt = chunk.get("content") if isinstance(chunk, dict) else None
                    if isinstance(excerpt, str) and excerpt.strip():
                        name = chunk.get("document_name") or "知识库原文"
                        chunk["citation"] = current_evidence.get().add_material(f"RAGFlow：{name}", excerpt)
            return json.dumps(result, ensure_ascii=False, default=str)[:16000]
        except Exception:
            logger.warning("RAGFlow lookup failed")
            return evidence_gap("知识库检索失败，请检查 RAGFlow 服务与聊天助手配置。")

    return search_knowledge
