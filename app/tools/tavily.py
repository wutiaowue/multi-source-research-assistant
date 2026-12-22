import json
import logging

from langchain_core.tools import tool
from tavily import TavilyClient

from ..config import Settings
from ..evidence import current_evidence, web_url
from ..services.context import cached_query, current_task, evidence_gap, query_cache
from .queries import neutral_query

logger = logging.getLogger(__name__)
MAX_WEB_QUERIES = 8
MAX_RESULTS = 6


def web_tool(settings: Settings):
    @tool
    async def search_web(query: str) -> str:
        """用主体、时间、指标和来源搜索公开网页，不预填答案。返回标题、URL 和相关摘录。"""
        query = neutral_query(query)
        if not query:
            return "请提供主体和指标，不要将待查数值作为检索词。"
        key = ("web", query.casefold())
        task = current_task.get()
        if key not in query_cache.get():
            if task.web_queries >= MAX_WEB_QUERIES:
                return evidence_gap("本轮已达到网页检索次数上限。")
            task.web_queries += 1
        try:
            response = await cached_query(
                key, TavilyClient(api_key=settings.tavily_key).search, query, max_results=MAX_RESULTS, timeout=25
            )
            results = [
                {"title": result["title"], "url": result["url"], "excerpt": result.get("content", "")[:1600]}
                for result in response.get("results", [])[:MAX_RESULTS]
            ]
        except Exception:
            logger.warning("Tavily search failed")
            return evidence_gap("公开资料检索失败，请检查 Tavily 配置、额度或网络。")
        for result in results:
            if isinstance(result["url"], str) and web_url(result["url"]):
                excerpt = f"{result['title']}\n{result['excerpt']}"
                result["citation"] = current_evidence.get().add(result["url"], "原网页", excerpt)
        return json.dumps(results, ensure_ascii=False)

    return search_web
