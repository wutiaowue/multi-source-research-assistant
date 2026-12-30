import asyncio
import json
from dataclasses import replace
from threading import Event
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from langchain.agents.middleware import ModelRequest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from mysql.connector import OperationalError
from tavily import TavilyClient

from app.agent.prompts import word_limit
from app.agent.subagents.web import finish_web_lookup
from app.config import Settings
from app.documents.reports import visible_length
from app.services.context import task_context
from app.services.state import ResearchTask, Session
from app.tools.mysql import database_tool
from app.tools.tavily import web_source_tool, web_tool


class SearchTests(IsolatedAsyncioTestCase):
    def setUp(self):
        settings = replace(Settings.load(), tavily_key="fixture", mysql_password="fixture")
        self.web = web_tool(settings)
        self.read_source = web_source_tool(settings)
        self.database = database_tool(settings)
        self.search = self.enterContext(patch.object(TavilyClient, "search", return_value={"results": [
            {"title": "年报", "url": "https://example.org", "content": "销量"},
        ]}))
        self.session = Session("session")
        self.task = ResearchTask("first", self.session.id, question="2024 年的新能源汽车销量是多少？")
        self.enterContext(task_context(self.task, self.session))

    async def test_search_and_extract_use_the_explicit_tavily_proxy(self):
        proxy = "http://127.0.0.1:7897"
        settings = replace(Settings.load(), tavily_key="fixture", tavily_proxy=proxy)
        source = "https://example.org"
        clients = []

        def make_client(**options):
            client = TavilyClient(**options)
            clients.append(client)
            return client

        with (
            patch("app.tools.tavily.TavilyClient", side_effect=make_client),
            patch.object(TavilyClient, "extract", return_value={"results": [{"url": source, "raw_content": "原文"}]}),
        ):
            self.assertIn("[[E1]]", await web_tool(settings).ainvoke("年报"))
            result = await web_source_tool(settings).ainvoke({"evidence_id": "E1", "focus": "统计期"})
        self.assertEqual(json.loads(result)["original_excerpt"], "原文")
        self.assertEqual(len(clients), 2)
        for client in clients:
            self.assertEqual(client.session.proxies, {"https": proxy})
            self.assertFalse(client.session.trust_env)

    async def test_neutral_queries_share_inflight_results_only_in_one_turn(self):
        first, second = await asyncio.gather(
            self.web.ainvoke("中汽协 2024年 新能源汽车销量 1286.6万辆 35.5%"),
            self.web.ainvoke("  中汽协  2024年  新能源汽车销量 "),
        )
        self.assertEqual(first, second)
        self.search.assert_called_once_with("中汽协 2024年 新能源汽车销量", max_results=6, timeout=25)
        with task_context(ResearchTask("next", self.session.id), self.session):
            await self.web.ainvoke("中汽协 2024年 新能源汽车销量")
        self.assertEqual(self.search.call_count, 2)

    async def test_keep_explicit_amounts_and_distinct_periods(self):
        self.task.question = "2024 年和 2025 年，10 万元以下的汽车销量各是多少？"
        for year in (2024, 2025):
            await self.web.ainvoke(f"{year}年 10万元以下 汽车销量 1,200万辆")
            self.assertEqual(self.search.call_args.args[0], f"{year}年 10万元以下 汽车销量")
        self.assertEqual(self.search.call_count, 2)

    async def test_no_unitless_guesses_or_guessed_release_date(self):
        self.task.question = "2024 年汽车销量及发布日期是什么？"
        await self.web.ainvoke("中汽协 2024年12月 汽车销量 1288.8 1286.6 1286 2025年1月13日 发布")
        self.assertEqual(self.search.call_args.args[0], "中汽协 2024年12月 汽车销量 发布")
        await self.web.ainvoke("中汽协 2024年1-12月 汽车销量 发布")
        self.assertEqual(self.search.call_args.args[0], "中汽协 2024年1-12月 汽车销量 发布")

    async def test_preserve_user_numbers_product_names_and_periods(self):
        self.task.question = "核实 2026-10 型号 QL-729B 的销量是否是 1120"
        query = "2026-10 QL-729B 1120 销量"
        await self.web.ainvoke(query)
        self.assertEqual(self.search.call_args.args[0], query)

    async def test_transient_search_failure_is_not_cached(self):
        self.search.side_effect = [TimeoutError(), self.search.return_value]
        with self.assertLogs("app.tools.tavily", level="WARNING"):
            self.assertIn("检索失败", await self.web.ainvoke("月度销量"))
        self.assertIn("[[E1]]", await self.web.ainvoke("月度销量"))
        self.assertEqual(self.search.call_count, 2)

    async def test_slow_provider_releases_shared_search_and_later_retry(self):
        released = Event()

        def slow_search(*args, **kwargs):
            released.wait(2)
            return self.search.return_value

        self.search.side_effect = slow_search
        try:
            with patch("app.tools.tavily.WEB_CALL_TIMEOUT", 0.04), self.assertLogs("app.tools.tavily", level="WARNING"):
                result = await asyncio.wait_for(asyncio.gather(
                    self.web.ainvoke("官方月报"), self.web.ainvoke("官方月报"),
                ), timeout=0.5)
                self.assertTrue(all("超时" in item for item in result))
            self.search.assert_called_once()
        finally:
            released.set()
        self.search.side_effect = None
        self.assertIn("[[E1]]", await self.web.ainvoke("官方月报"))

    async def test_web_model_hands_back_available_evidence_at_lookup_deadline(self):
        messages = [HumanMessage(content="核对月报"), ToolMessage(
            content="统计范围包括国内零售 [[E1]]", name="search_web", tool_call_id="first",
        )]
        request = ModelRequest(model=AsyncMock(), messages=messages,
                               tools=[self.web, self.read_source, SimpleNamespace(name="ls")])
        self.task.web_deadline = asyncio.get_running_loop().time() + 0.04

        async def handler(model_request):
            if model_request.tools:
                await asyncio.sleep(2)
            return model_request

        handle = AsyncMock(side_effect=handler)
        result = await asyncio.wait_for(finish_web_lookup.awrap_model_call(request, handle), timeout=0.5)
        self.assertEqual([tool.name for tool in handle.call_args_list[0].args[0].tools],
                         ["search_web", "read_web_source"])
        self.assertEqual(result.tools, [])
        self.assertIn("国内零售 [[E1]]", result.messages[-1].text)

    async def test_new_web_delegation_after_deadline_does_not_start_another_model_call(self):
        self.task.web_deadline = asyncio.get_running_loop().time() - 1
        request = ModelRequest(model=AsyncMock(), messages=[HumanMessage(content="补查月报")],
                               tools=[self.web, self.read_source])
        handler = AsyncMock()
        result = await finish_web_lookup.awrap_model_call(request, handler)
        handler.assert_not_called()
        self.assertIn("网页查找阶段已结束", result.result[0].text)

    def test_explicit_upper_bound_and_visible_characters(self):
        for text in ("限 120 字", "不超过120字", "120 字以内", "控制在 120 字"):
            self.assertEqual(word_limit(text), 120)
        self.assertIsNone(word_limit("对比 2024 年与 2025 年数据，至少 120 字"))
        self.assertEqual(visible_length("# 月报\n\n**42** 辆[证据 1](<https://example.org>)。"), 9)

    async def test_even_short_answers_keep_searching_until_the_budget_is_exhausted(self):
        messages = [HumanMessage(content="核对月报"), AIMessage(content="检索中")]
        messages.extend(ToolMessage(content=f"资料{i}", name="search_web", tool_call_id=str(i)) for i in range(3))
        request = ModelRequest(model=AsyncMock(), messages=messages, tools=[self.web])
        handler = AsyncMock()
        self.task.question += "限 120 字"
        self.task.web_queries = 19
        await finish_web_lookup.awrap_model_call(request, handler)
        self.assertEqual(handler.call_args.args[0].tools, [self.web])
        self.task.web_queries = 20
        await finish_web_lookup.awrap_model_call(request, handler)
        final = handler.call_args.args[0]
        self.assertEqual(final.tools, [])
        self.assertTrue(all(isinstance(m, HumanMessage) for m in final.messages))
        for text in ("核对月报", "资料0", "资料1", "资料2"):
            self.assertIn(text, final.messages[-1].text)

    async def test_official_domain_retrieves_original_text_with_its_own_cache_key(self):
        self.search.return_value["results"][0]["raw_content"] = "原文：统计范围仅包括国内零售。"
        query = "官方月报统计范围"
        await self.web.ainvoke(query)
        result = await self.web.ainvoke({"query": query, "official_domain": "EXAMPLE.ORG"})
        self.search.assert_called_with(query, max_results=6, timeout=25, include_domains=["example.org"],
                                       include_raw_content="markdown")
        self.assertIn("统计范围仅包括国内零售", json.loads(result)[0]["original_excerpt"])
        self.assertEqual(result, await self.web.ainvoke({"query": query, "official_domain": "example.org"}))
        self.assertEqual(self.search.call_count, 2)

    async def test_read_registered_source_with_separate_budget_after_search_cap(self):
        await self.web.ainvoke("官方月报")
        self.task.web_queries = 20
        request = ModelRequest(model=AsyncMock(), messages=[HumanMessage(content="核对月报")],
                               tools=[self.web, self.read_source])
        handler = AsyncMock()
        await finish_web_lookup.awrap_model_call(request, handler)
        self.assertEqual(handler.call_args.args[0].tools, [self.read_source])

        with patch.object(TavilyClient, "extract", return_value={"results": [
            {"url": "https://example.org/", "raw_content": "统计范围仅包括国内零售。"},
        ]}) as extract:
            params = {"evidence_id": "[[E1]]", "focus": "统计范围"}
            first, duplicate = await asyncio.gather(self.read_source.ainvoke(params), self.read_source.ainvoke(params))
            self.assertEqual(first, duplicate)
            self.assertEqual(json.loads(first)["citation"], "[[E1]]")
            self.assertIn("国内零售", json.loads(first)["original_excerpt"])
            self.assertIn("编号", await self.read_source.ainvoke({**params, "evidence_id": "E99"}))
            extract.assert_called_once_with(["https://example.org"], query="统计范围", chunks_per_source=3,
                                            format="markdown", timeout=25)
            self.assertEqual(self.task.web_queries, 20)
            self.assertEqual(self.task.web_reads, 1)
            _, sources = self.session.evidence.resolve("[[E1]]")
            self.assertEqual(sources["E1"]["label"], "网页原文")
            self.assertEqual(sources["E1"]["excerpt"], "统计范围仅包括国内零售。")
            self.task.web_reads = 4
            self.assertIn("上限", await self.read_source.ainvoke({**params, "focus": "发布时间"}))
            extract.assert_called_once()

        reading = ToolMessage(content=first, name="read_web_source", tool_call_id="read")
        await finish_web_lookup.awrap_model_call(request.override(messages=[*request.messages, reading]), handler)
        self.assertEqual(handler.call_args.args[0].tools, [])
        self.assertIn("国内零售", handler.call_args.args[0].messages[-1].text)

    async def test_extraction_without_original_text_does_not_upgrade_citation(self):
        await self.web.ainvoke("官方月报")
        params = {"evidence_id": "E1", "focus": "统计范围"}
        with patch.object(TavilyClient, "extract", side_effect=[
            {"results": [{"url": "https://other.example.org", "raw_content": "其他来源"}]},
            {"results": [{"url": "https://example.org", "raw_content": "国内零售"}]},
        ]):
            self.assertIn("未取得", await self.read_source.ainvoke(params))
            self.assertEqual(self.session.evidence.resolve("[[E1]]")[1]["E1"]["label"], "原网页")
            self.assertEqual(json.loads(await self.read_source.ainvoke(params))["original_excerpt"], "国内零售")

    async def test_all_segments_cover_concurrent_queries_but_not_other_months(self):
        with patch("app.tools.mysql.MySQLConnectionPool") as connect:
            connection = connect.return_value.get_connection.return_value
            cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = [
                {"period": "2026-10", "segment": segment, "units": units, "scope": "国内零售"}
                for segment, units in [("纯电动", 2400), ("插电混动", 1500)]
            ]
            period = {"start_month": "2026-10", "end_month": "2026-10"}
            results = await asyncio.gather(*(
                self.database.ainvoke({**period, "segment": segment}) for segment in ("", "BEV", "PHEV", "纯电动")
            ))
            self.assertEqual(cursor.execute.call_count, 1)
            rows = json.loads(results[0])
            self.assertEqual(json.loads(results[1]), [rows[0]])
            self.assertEqual(json.loads(results[2]), [rows[1]])
            self.assertEqual(results[1], results[3])
            await self.database.ainvoke({"start_month": "2026-09", "end_month": "2026-09"})
            self.assertEqual(cursor.execute.call_count, 2)
            self.assertEqual(connect.call_count, 1)
            self.assertEqual(connect.call_args.kwargs["pool_size"], 3)
            self.assertTrue(connect.call_args.kwargs["pool_reset_session"])
            self.assertEqual(connection.__exit__.call_count, 2)

    async def test_do_not_filter_a_truncated_result_as_if_complete(self):
        with patch("app.tools.mysql.MySQLConnectionPool") as connect:
            connection = connect.return_value.get_connection.return_value
            cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
            row = {"period": "2026-10", "segment": "纯电动", "units": 2400, "scope": "国内零售"}
            cursor.fetchall.side_effect = [[dict(row) for _ in range(240)], []]
            period = {"start_month": "2024-11", "end_month": "2026-10"}
            await self.database.ainvoke(period)
            await self.database.ainvoke({**period, "segment": "插电混动"})
            self.assertEqual(cursor.execute.call_count, 2)

    async def test_failed_query_returns_connection_and_retry_uses_same_pool(self):
        with patch("app.tools.mysql.MySQLConnectionPool") as create_pool:
            connection = create_pool.return_value.get_connection.return_value
            cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
            cursor.execute.side_effect = [OperationalError("fixture query failed"), None]
            cursor.fetchall.return_value = []
            period = {"start_month": "2026-10", "end_month": "2026-10"}
            self.assertIn("业务数据查询失败", await self.database.ainvoke(period))
            self.assertEqual(json.loads(await self.database.ainvoke(period)), [])
            self.assertEqual(connection.__exit__.call_count, 2)
            self.assertEqual(create_pool.call_count, 1)

    async def test_database_checks_month_bounds_before_connecting(self):
        periods = [("2026-13", "2026-12"), ("2026-10", "2026-09"), ("2024-10", "2026-10")]
        with patch("app.tools.mysql.MySQLConnectionPool") as connect:
            for start, end in periods:
                with self.subTest(start=start, end=end):
                    result = await self.database.ainvoke({"start_month": start, "end_month": end})
                    self.assertIn("查询月份", result)
            connect.assert_not_called()

    async def test_web_caps_distinct_queries_and_response_size(self):
        self.search.return_value["results"] *= 12
        results = []
        for source in "ABCDEFGHIJKLMNOPQRSTU":
            results.append(await self.web.ainvoke(f"示例来源 {source} 月度销量"))
        self.assertEqual(self.search.call_count, 20)
        self.assertEqual(len(json.loads(results[0])), 6)
        self.assertEqual(len(json.loads(results[19])), 6)
        self.assertIn("上限", results[-1])
        self.assertEqual(await self.web.ainvoke("示例来源 A 月度销量"), results[0])
