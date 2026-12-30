import asyncio
import json
import logging
import re
from urllib.parse import urlsplit

from langchain_core.tools import tool
from tavily import TavilyClient
from tavily.errors import TimeoutError as TavilyTimeoutError

from ..config import Settings
from ..evidence import current_evidence, web_url
from ..models import endpoint_host
from ..services.context import cached_query, current_task, evidence_gap, query_cache
from .queries import neutral_query

logger = logging.getLogger(__name__)
MAX_WEB_QUERIES = 20
MAX_WEB_READS = 4
MAX_RESULTS = 6
WEB_CALL_TIMEOUT = 25


def tavily_client(settings: Settings) -> TavilyClient:
    if not settings.tavily_proxy:
        return TavilyClient(api_key=settings.tavily_key)
    client = TavilyClient(api_key=settings.tavily_key, proxies={"https": settings.tavily_proxy})
    client.session.trust_env = False
    return client


def web_call_deadline() -> float:
    return min(current_task.get().web_deadline, asyncio.get_running_loop().time() + WEB_CALL_TIMEOUT)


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
                key, tavily_client(settings).search, query, max_results=MAX_RESULTS, timeout=25,
                deadline=web_call_deadline(), **options,
            )
            results = []
            for source in response.get("results", [])[:MAX_RESULTS]:
                result = {"title": source["title"], "url": source["url"], "excerpt": source.get("content", "")[:1600]}
                if domain and isinstance(raw := source.get("raw_content"), str) and raw.strip():
                    result["original_excerpt"] = raw[:4000]
                results.append(result)
        except Exception as exc:
            logger.warning("Tavily search failed (%s)", type(exc).__name__)
            timed_out = isinstance(exc, (TimeoutError, TavilyTimeoutError))
            return evidence_gap("公开资料检索失败：Tavily 请求超时。" if timed_out
                                else "公开资料检索失败，请检查 Tavily 配置、额度或网络。")
        for result in results:
            if isinstance(result["url"], str) and web_url(result["url"]):
                excerpt = f"{result['title']}\n{result['excerpt']}"
                if original := result.get("original_excerpt"):
                    excerpt += "\n" + original
                result["citation"] = current_evidence.get().add(result["url"], "原网页", excerpt)
        return json.dumps(results, ensure_ascii=False)

    return search_web


def extract_original(client: TavilyClient, url: str, focus: str) -> str:
    target = urlsplit(url)
    response = client.extract([url], query=focus, chunks_per_source=3, format="markdown", timeout=25)
    for source in response.get("results", []):
        returned = urlsplit(source.get("url", ""))
        if (returned.netloc, returned.path.rstrip("/"), returned.query) == (
            target.netloc, target.path.rstrip("/"), target.query,
        ):
            if isinstance(raw := source.get("raw_content"), str) and raw.strip():
                return raw.strip()[:6000]
    raise ValueError("Tavily did not provide original text for the requested source")


def web_source_tool(settings: Settings):
    @tool
    async def read_web_source(evidence_id: str, focus: str) -> str:
        """查阅已检索网页中与问题相关的原文。evidence_id 是 E1 等来源编号，focus 是要核对的条款、日期或口径。"""
        key = evidence_id.strip().removeprefix("[[").removesuffix("]]").upper()
        evidence = current_evidence.get()
        source = evidence.entries.get(key)
        if not source or source[1] not in {"原网页", "网页原文"} or not web_url(source[0]):
            return "请使用网页检索返回的有效证据编号。"
        url = source[0]
        try:
            endpoint_host(f"https://{urlsplit(url).netloc}")
        except ValueError:
            return "该证据编号未指向可查阅的公网网页。"
        focus = " ".join(focus.split())[:300]
        if not focus:
            return "请说明要核对的内容，例如条款、日期或统计口径。"
        task = current_task.get()
        cache_key = ("web-read", key, focus.casefold())
        if cache_key not in query_cache.get():
            if task.web_reads >= MAX_WEB_READS:
                return evidence_gap("本轮已达到网页原文查阅次数上限。")
            task.web_reads += 1
        try:
            excerpt = await cached_query(cache_key, extract_original, tavily_client(settings),
                                         url, focus, deadline=web_call_deadline())
        except ValueError:
            return evidence_gap(f"未取得证据 {key} 的原文片段，可换用发布方的其他原始文件。")
        except (TimeoutError, TavilyTimeoutError):
            logger.warning("Tavily extraction timed out")
            return evidence_gap(f"查阅证据 {key} 的网页原文超时。")
        except Exception:
            logger.warning("Tavily extraction failed")
            return evidence_gap(f"查阅证据 {key} 的网页原文失败，请检查 Tavily 配置、额度或网络。")
        citation = evidence.add(url, "网页原文", excerpt, primary=True)
        return json.dumps({"url": url, "citation": citation, "original_excerpt": excerpt}, ensure_ascii=False)

    return read_web_source
