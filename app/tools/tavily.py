import json
import logging
import re

from langchain_core.tools import tool
from tavily import TavilyClient

from ..config import Settings
from ..evidence import current_evidence, web_url
from ..services.context import cached_query, current_task, evidence_gap, query_cache
from .queries import neutral_query

logger = logging.getLogger(__name__)
MAX_WEB_QUERIES = 20
MAX_RESULTS = 6


def web_tool(settings: Settings):
    @tool
    async def search_web(query: str, official_domain: str = "") -> str:
        """根据主体、时间、指标和发布方搜索网页。已知官方站点时用 official_domain 指定纯域名并读取原文。"""
        query = neutral_query(query)
        if not query:
            return "请提供主体和指标，不要将待查数值作为检索词。"
        domain = official_domain.strip().lower().rstrip(".")
        if domain and not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z][a-z0-9-]*", domain):
            return "official_domain 仅接受官方站点的域名。"
        key = ("web", query.casefold(), domain)
        task = current_task.get()
        if key not in query_cache.get():
            if task.web_queries >= MAX_WEB_QUERIES:
                return evidence_gap("本轮已达到网页检索次数上限。")
            task.web_queries += 1
        try:
            options = {"include_domains": [domain], "include_raw_content": "markdown"} if domain else {}
            response = await cached_query(
                key, TavilyClient(api_key=settings.tavily_key).search, query, max_results=MAX_RESULTS, timeout=25,
                **options,
            )
            results = []
            for source in response.get("results", [])[:MAX_RESULTS]:
                result = {"title": source["title"], "url": source["url"], "excerpt": source.get("content", "")[:1600]}
                if domain and isinstance(raw := source.get("raw_content"), str) and raw.strip():
                    result["original_excerpt"] = raw[:4000]
                results.append(result)
        except Exception:
            logger.warning("Tavily search failed")
            return evidence_gap("公开资料检索失败，请检查 Tavily 配置、额度或网络。")
        for result in results:
            if isinstance(result["url"], str) and web_url(result["url"]):
                excerpt = f"{result['title']}\n{result['excerpt']}"
                if original := result.get("original_excerpt"):
                    excerpt += "\n" + original
                result["citation"] = current_evidence.get().add(result["url"], "原网页", excerpt)
        return json.dumps(results, ensure_ascii=False)

    return search_web
