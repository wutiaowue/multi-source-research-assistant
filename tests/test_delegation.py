import asyncio
import json
import os
import re
from dataclasses import replace
from io import BytesIO
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from openpyxl import Workbook
from tavily import TavilyClient

from app.agent.llm import create_llm
from app.agent.main_agent import build_agent
from app.config import Settings
from app.main import create_app
from app.services.reports import build_chat_reply
from app.services.research_runner import source_result
from app.services.state import ResearchTask
from app.tools.ragflow import TimedRAGFlow
from tests.e2e_fixtures import AUTH_HEADERS, TEST_TOKEN, call, stream_message


class DelegationTests(TestCase):
    def setUp(self):
        self.settings = replace(
            Settings.load(), app_token=TEST_TOKEN, allowed_hosts=("testserver",),
            tavily_key="fixture", mysql_password="fixture",
            ragflow_key="fixture", ragflow_url="http://fixture.invalid",
        )
        self.web = self.enterContext(patch.object(TavilyClient, "search", return_value={"results": [
            {"title": "月报", "url": "https://example.org", "content": "公开样例"},
        ]}))
        self.database = self.enterContext(patch("app.tools.mysql.MySQLConnectionPool"))
        self.knowledge = self.enterContext(patch.object(TimedRAGFlow, "list_chats"))
        self.results = []
        self.delegations = []

    def run_task(self, question, responses, *, files=None, frames=None, expected_state="completed",
                 follow_up=None, **legacy):
        results = self.results
        delegations = self.delegations

        class RecordingModel(FakeMessagesListChatModel):
            def bind_tools(self, tools, **kwargs):
                delegations.extend(tool.description for tool in tools if getattr(tool, "name", None) == "task")
                return self.bind(**kwargs)

            async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
                if isinstance(messages[-1], ToolMessage):
                    results.append((messages[-1].name, messages[-1].text))
                return self._generate(messages, stop, **kwargs)

        class StreamingModel(RecordingModel):
            async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
                reply = await self._agenerate(messages, stop, run_manager, **kwargs)
                async for chunk in stream_message(reply.generations[0].message):
                    yield chunk

        def factory(settings, checkpointer):
            model = StreamingModel if frames is not None else RecordingModel
            return build_agent(settings, checkpointer, model=model(responses=responses))

        with TemporaryDirectory() as directory:
            app = create_app(data_dir=Path(directory), agent_factory=factory, settings=self.settings)
            with TestClient(app, headers=AUTH_HEADERS) as client:
                response = client.post("/api/tasks", data={"question": question, **legacy}, files=files)
                self.assertEqual(response.status_code, 202, response.text)
                task = response.json()
                self.assertEqual(task["state"], "queued")
                with client.websocket_connect(f"/ws/{task['id']}") as ws:
                    while task["state"] in {"queued", "running"}:
                        task = ws.receive_json()
                        if frames is not None:
                            frames.append(task)
                self.assertEqual(task["state"], expected_state, task)
                if follow_up:
                    self.assertEqual(client.get(f"/api/tasks/{task['id']}/files/report.md").text, task["markdown"])
                    response = client.post("/api/tasks", data={"question": follow_up, "session_id": task["session_id"]})
                    self.assertEqual(response.status_code, 202, response.text)
                    answer = response.json()
                    with client.websocket_connect(f"/ws/{answer['id']}") as ws:
                        while answer["state"] in {"queued", "running"}:
                            answer = ws.receive_json()
                    history = client.get(f"/api/history/{task['session_id']}").json()["turns"]
                    self.assertEqual([turn["task"] for turn in history], [task, answer])
                    self.assertEqual(client.get(f"/api/tasks/{answer['id']}/files/report.md").status_code, 404)
                    return task, answer
                return task

    def test_simple_answer_streams_without_research_or_report(self):
        frames = []
        answer = ("毛利率是毛利占营业收入的比例。用收入减去对应的营业成本，再用差额除以收入。"
                  "例如某件商品卖 100 元，成本是 60 元，毛利为 40 元，毛利率就是 40%。"
                  "这 40 元还要覆盖销售和管理等费用。")
        with patch.dict(os.environ, {"STREAM_DRAFT": "0"}):
            task = self.run_task("毛利率是什么意思", [
                AIMessage(content="【直接回答】\n" + answer),
            ], frames=frames)
        self.assertEqual(task["mode"], "answer")
        self.assertEqual(task["markdown"], answer)
        self.assertTrue(any(frame.get("draft") for frame in frames))
        self.assertTrue(all("【直接回答】" not in frame.get("draft", "") for frame in frames))
        self.assertEqual(task["files"], [])
        self.assertEqual(self.results, [])
        self.assertFalse(any(event["kind"] in {"tool", "scope", "export"} for event in task["events"]))

    def test_attachment_database_report_then_direct_follow_up(self):
        workbook = Workbook()
        workbook.active.append(["月份", "口径", "销量（辆）"])
        workbook.active.append(["2026-10", "国内零售", 120])
        upload = BytesIO()
        workbook.save(upload)
        rows = [dict(group="国内零售销量", period="2026-10", basis="国内零售", definition="", unit="辆",
                     value=value, evidence=source) for value, source in [("120", "E2"), ("100", "M1")]]
        cursor = self.database.return_value.get_connection.return_value.__enter__.return_value
        cursor.cursor.return_value.__enter__.return_value.fetchall.return_value = [
            {"period": "2026-10", "segment": "样例", "units": 100, "scope": "国内零售"},
        ]
        task, answer = self.run_task("将附件里的 10 月销量和业务库核对", [
            call("read_uploaded_file", "attachment-id", filename="敏感销量.xlsx"),
            call("task", "delegate", description="内部查询", subagent_type="database-research"),
            call("lookup_monthly_sales", "db-id", start_month="2026-10", end_month="2026-10"),
            AIMessage(content="业务库 100 辆 [[M1]]"),
            AIMessage(content="# 销量核对\n\n10 月相差 20 辆，附件 120 辆 [[E2]]，业务库 100 辆 [[M1]]。"
                      f"\n\n```scope-check\n{json.dumps(rows, ensure_ascii=False)}\n```"),
            AIMessage(content="【直接回答】\n差异出在 10 月，附件比业务库多 20 辆 [[E2]] [[M1]]。"),
        ], files={"files": ("敏感销量.xlsx", upload.getvalue())},
            follow_up="刚才的差异主要出在哪个月")
        starts = [event for event in task["events"] if event["kind"] == "tool"]
        finishes = [event for event in task["events"] if event["kind"] == "tool_result"]
        self.assertEqual([event["tool"] for event in starts], ["read_uploaded_file", "lookup_monthly_sales"])
        self.assertEqual([event["step_id"] for event in starts], [event["step_id"] for event in finishes])
        self.assertNotIn("敏感销量", str(task["events"]))
        self.assertIn("相差 20 辆", task["markdown"])
        self.assertIn("来源片段有对应信息", task["markdown"])
        self.assertEqual(set(task["evidence"]), {"E2", "M1"})
        self.assertEqual(answer["mode"], "answer")
        self.assertEqual(set(answer["evidence"]), {"E2", "M1"})
        self.assertEqual(answer["files"], [])
        self.assertFalse(any(event["kind"] == "tool" for event in answer["events"]))

    def test_critical_public_evidence_gap_is_researched_before_export(self):
        task = self.run_task("查官方月报的统计范围", [
            call("task", "first", description="查月报", subagent_type="web-research"),
            call("search_web", "first-search", query="公开月报"),
            AIMessage(content="统计范围仍待查。"),
            AIMessage(content="关键证据未核实：缺少官方统计范围。"),
            call("task", "second", description="补查统计范围", subagent_type="web-research"),
            call("search_web", "second-search", query="官方月报 统计范围"),
            AIMessage(content="取到公开样例 [[E1]]。"),
            AIMessage(content="# 月报\n\n统计范围已有来源 [[E1]]。"),
        ])
        self.assertEqual(self.web.call_count, 2)
        self.assertIn("统计范围已有来源", task["markdown"])
        self.assertTrue(any("补查" in event["message"] for event in task["events"]))

    def test_unresolved_critical_evidence_is_not_exported_as_a_report(self):
        task = self.run_task("查官方月报的统计范围", [
            call("task", "delegate", description="查月报", subagent_type="web-research"),
            call("search_web", "web", query="公开月报"),
            AIMessage(content="统计范围仍待查。"),
            AIMessage(content="关键证据未核实：缺少官方统计范围。"),
            AIMessage(content="关键证据未核实：缺少官方统计范围。"),
        ], expected_state="failed")
        self.assertEqual(task["files"], [])
        self.assertEqual(task["markdown"], "")
        self.assertIn("缺少官方统计范围", task["notice"])
        self.assertEqual(task["events"][-1]["message"], "关键证据未核实")

    def test_unspecified_heyball_rules_use_a_citable_official_edition(self):
        pages = {1: "Rules of Heyball\nEffective 2025-08-16", 8: "The table is open after the break."}
        with patch("app.services.rulebooks.fetch_heyball_pages", new_callable=AsyncMock, return_value=pages) as read:
            task = self.run_task("中式八球台球规则", [
                AIMessage(content="# 中式八球规则\n\n按 WPA 2025-08-16 版，开球后仍为开放台 [[E2]]。"),
            ])
        read.assert_awaited_once()
        self.web.assert_not_called()
        self.assertIn("2025-08-16", task["markdown"])
        source = task["evidence"]["E2"]
        self.assertEqual(source["url"], "https://wpapool.com/wp-content/uploads/2025/08/250816-Rules-of-Heyball.pdf#page=8")
        self.assertIn("The table is open", source["excerpt"])

    def test_explicit_heyball_scope_does_not_preselect_wpa(self):
        questions = ("中国台球协会的中式八球台球规则", "乔氏 2024 年中式八球规则", "中式八球台球规则，对比两个协会")
        with patch("app.services.rulebooks.fetch_heyball_pages", new_callable=AsyncMock) as read:
            for question in questions:
                with self.subTest(question=question):
                    self.run_task(question, [AIMessage(content="# 规则\n\n按指定范围查阅。")])
        read.assert_not_awaited()

    def test_unavailable_rulebook_can_be_researched_normally(self):
        with patch("app.services.rulebooks.fetch_heyball_pages", side_effect=TimeoutError):
            task = self.run_task("中式八球台球规则", [
                call("task", "delegate", description="查中式八球规则", subagent_type="web-research"),
                call("search_web", "web", query="中式八球官方规则"),
                AIMessage(content="找到适用规则 [[E1]]。"),
                AIMessage(content="# 规则\n\n核心规则 [[E1]]。"),
            ])
        self.web.assert_called_once()
        self.assertEqual(task["evidence"]["E1"]["url"], "https://example.org")

    def test_missing_detail_is_checked_against_registered_original_and_cited(self):
        source_url = "https://example.org/monthly/report?edition=10#scope"
        self.web.return_value["results"][0]["url"] = source_url
        with patch.object(TavilyClient, "extract", return_value={"results": [
            {"url": source_url, "raw_content": "统计范围仅包括国内零售。"},
        ]}) as extract:
            task = self.run_task("查官方月报的统计范围", [
                call("task", "delegate", description="查月报", subagent_type="web-research"),
                call("search_web", "web", query="公开月报"),
                AIMessage(content="找到月报 [[E1]]，摘要未提供统计范围。"),
                AIMessage(content="关键证据未核实：月报统计范围待查。"),
                call("task", "follow-up", description="查阅月报 [[E1]] 的统计范围", subagent_type="web-research"),
                call("read_web_source", "read", evidence_id="E1", focus="统计范围"),
                AIMessage(content="月报原文仅包括国内零售 [[E1]]。"),
                AIMessage(content="# 月报\n\n## 核心结论\n\n统计范围仅包括国内零售 [[E1]]。"),
            ])
        self.web.assert_called_once()
        extract.assert_called_once()
        self.assertEqual(task["evidence"]["E1"]["label"], "网页原文")
        self.assertIn("## 核心结论", task["markdown"])
        events = [event for event in task["events"] if event.get("tool") == "read_web_source"]
        self.assertEqual([event["message"] for event in events], ["正在查阅网页原文", "已查阅网页原文"])
        self.assertNotIn("source_url", events[0])
        self.assertEqual(events[1]["source_url"], source_url)

    def test_original_source_event_omits_links_with_credentials(self):
        for url in ("https://example.org/signed?token=opaque", "https://example.org/fixture%2Dsecret"):
            with self.subTest(url=url):
                item = ToolMessage(
                    content=json.dumps({"url": url, "original_excerpt": "原文"}), tool_call_id="read",
                )
                message, phase, details = source_result(item, "read_web_source", re.compile("fixture-secret"))
                self.assertEqual((message, phase, details), ("已查阅网页原文 · example.org", "done", {}))

    def test_streamed_report_only_shows_root_answer_and_replaces_draft(self):
        tool_call = call("task", "delegate", description="查月报", subagent_type="web-research")
        tool_call.content = "工具调用中的文本"
        report = "# 月报\n\n## 结论\n\n公开样例 [[E1]]。" + "这是最终正文。" * 30
        frames = []
        with patch.dict(os.environ, {"STREAM_DRAFT": "1"}):
            task = self.run_task("查公开月报", [
                tool_call, call("search_web", "web", query="公开月报"),
                AIMessage(content="专家正文 [[E1]]"), AIMessage(content=report),
            ], frames=frames)
        drafts = [frame["draft"] for frame in frames if frame.get("draft")]
        self.assertGreaterEqual(len(set(drafts)), 2)
        self.assertTrue(all(current.startswith(previous) for previous, current in pairwise(drafts)))
        self.assertEqual(drafts[-1], report)
        self.assertTrue(all(frame["markdown"] == "" for frame in frames if frame.get("draft")))
        self.assertTrue(all("工具调用中的文本" not in draft and "专家正文" not in draft for draft in drafts))
        self.assertNotIn("draft", task)
        self.assertNotIn("[[E1]]", task["markdown"])
        self.assertIn("https://example.org", task["markdown"])

    def test_draft_stream_can_be_disabled(self):
        frames = []
        with patch.dict(os.environ, {"STREAM_DRAFT": "0"}):
            task = self.run_task("整理报告", [AIMessage(content="# 报告\n\n完成。")], frames=frames)
        self.assertTrue(all("draft" not in frame for frame in frames))
        self.assertIn("完成。", task["markdown"])

    def test_public_only(self):
        task = self.run_task("只查 2026 年 10 月的公开月报", [
            call("task", "delegate", description="查 2026 年 10 月月报", subagent_type="web-research"),
            call("search_web", "web", query="2026 年 10 月月报"),
            AIMessage(content="公开样例 [[E1]]"),
            AIMessage(content="# 月报\n\n公开样例 [[E1]]"),
        ])
        self.assertEqual([name for name, _ in self.results], ["search_web", "task"])
        self.assertIn("公开样例", self.results[0][1])
        self.assertEqual(task["evidence"]["E1"]["url"], "https://example.org")
        starts = [event for event in task["events"] if event["kind"] == "tool"]
        self.assertEqual([event["tool"] for event in starts], ["search_web"])
        finishes = [event for event in task["events"] if event["kind"] == "tool_result" and "tool" in event]
        self.assertEqual([event["tool"] for event in finishes], ["search_web"])
        self.assertEqual(starts[0]["step_id"], finishes[0]["step_id"])
        self.assertEqual(finishes[0]["sources_count"], 1)
        self.assertGreaterEqual(finishes[0]["duration_ms"], 0)
        self.assertTrue(task["chat_reply"].startswith("我把研报整理好了。"))
        self.assertIn("摘要和全文都可以查看。", task["chat_reply"])
        self.assertNotIn(task["chat_reply"], task["markdown"])
        self.web.assert_called_once_with("2026 年 10 月月报", max_results=6, timeout=25)
        self.database.assert_not_called()
        self.knowledge.assert_not_called()

    def test_tool_progress_excludes_arguments_reasoning_and_raw_findings(self):
        query = r"销量 fixture C:\private\config.txt https://example.org/path?token=leak api_key=another " + "数" * 250
        model_call = call("search_web", "web", query=query)
        model_call.additional_kwargs["reasoning_content"] = "原始推理内容不应下发"
        task = self.run_task("查公开月报", [
            call("task", "delegate", description="查月报", subagent_type="web-research"),
            model_call,
            AIMessage(content="未经脱敏的专家结果 [[E1]]"),
            AIMessage(content="# 月报\n\n公开样例 [[E1]]"),
        ])
        self.assertTrue(all("args" not in event for event in task["events"]))
        for secret in ("fixture", "private", "leak", "another", "原始推理内容不应下发", "未经脱敏的专家结果"):
            self.assertNotIn(secret, str(task["events"]))
        self.assertFalse(any(event["kind"] in {"think", "finding"} for event in task["events"]))

    def test_reasoning_round_trips_to_deepseek_with_tool_results(self):
        model = create_llm(replace(self.settings, deepseek_key="fixture"))
        message = call("search_web", "web", query="公开月报")
        message.additional_kwargs["reasoning_content"] = "保留模型推理以继续工具调用"
        payload = model._get_request_payload([
            ("user", "查月报"), message, ToolMessage(content="公开月报", tool_call_id="web"),
        ], tools=[{"type": "function", "function": {"name": "search_web"}}])
        self.assertEqual(payload["messages"][1]["reasoning_content"], message.additional_kwargs["reasoning_content"])

    def test_attachment_only(self):
        task = self.run_task("只根据附件提炼要点", [
            call("read_uploaded_file", "read", filename="纪要.txt"),
            AIMessage(content="# 纪要\n\n会议定于周三 [[M1]]"),
        ], files={"files": ("纪要.txt", "会议定于周三".encode())})
        self.assertEqual(task["events"][0]["kind"], "queued")
        self.assertEqual([name for name, _ in self.results], ["read_uploaded_file"])
        self.assertIn("会议定于周三", self.results[0][1])
        self.web.assert_not_called()
        self.database.assert_not_called()
        self.knowledge.assert_not_called()

    def test_rewrite_over_limit_without_searching_again_or_losing_evidence(self):
        row = ('[{"group":"销量","value":"42","unit":"辆","period":"2026-10","basis":"零售",'
               '"definition":"","evidence":"E1"}]')
        task = self.run_task("核对销量，限 30 字。", [
            call("task", "delegate", description="查月报", subagent_type="web-research"),
            call("search_web", "web", query="销量 月报"),
            AIMessage(content="销量 42 辆 [[E1]]"),
            AIMessage(
                content="# 月报\n\n销量为 42 辆 [[E1]]。" + "多余说明。" * 10 + "\n\n```scope-check\n" + row + "\n```",
            ),
            AIMessage(content="# 月报\n\n销量 42 辆 [[E1]]。"),
        ])
        self.web.assert_called_once()
        body, scope = task["markdown"].split("## 数据口径检查")
        self.assertNotIn("多余说明", body)
        self.assertIn("42 辆", body)
        self.assertIn("https://example.org", body)
        self.assertIn("42 辆", scope)

    def test_overlong_rewrite_preserves_complete_claim_and_citation(self):
        task = self.run_task("销量是多少？限 20 字。", [
            call("task", "delegate", description="查月报", subagent_type="web-research"),
            call("search_web", "web", query="月报"),
            AIMessage(content="销量 42 辆 [[E1]]"),
            AIMessage(content="# 月报\n\n销量 42 辆 [[E1]]。" + "次要详情。" * 20),
            AIMessage(content="# 月报\n\n销量 42 辆 [[E1]]。" + "更多无关细节。" * 4),
        ])
        body = task["markdown"].split("## 数据口径检查")[0]
        self.assertIn("42 辆", body)
        self.assertIn("](<https://example.org>)", body)
        self.assertNotIn("无关细节", body)
        self.web.assert_called_once()

    def test_shortening_keeps_evidence_from_later_subquestions(self):
        self.web.return_value["results"].append({
            "title": "行业年报", "url": "https://example.org/year", "content": "行业销量",
        })
        task = self.run_task("比较两份报告销量，限 50 字。", [
            call("task", "delegate", description="查两份报告", subagent_type="web-research"),
            call("search_web", "web", query="月报和年报"),
            AIMessage(content="月销 42 辆 [[E1]]，年销 500 辆 [[E2]]"),
            AIMessage(content="# 对比\n\n月销42辆[[E1]]。" + "多余描述。" * 24 + "年销500辆[[E2]]。"),
            AIMessage(content="# 对比\n\n月销42辆[[E1]]。" + "多余描述。" * 8 + "年销500辆[[E2]]。"),
            AIMessage(content="# 对比\n\n月销42辆[[E1]]，年销500辆[[E2]]，周期不同不可比。"),
        ])
        body = task["markdown"].split("## 数据口径检查")[0]
        self.assertIn("42辆", body)
        self.assertIn("500辆", body)
        self.assertIn("不可比", body)
        self.assertEqual(set(task["evidence"]), {"E1", "E2"})
        self.web.assert_called_once()

    def test_unavailable_source(self):
        self.settings = replace(self.settings, ragflow_key="")
        task = self.run_task("只查知识库的零售口径", [AIMessage(content="# 口径\n\n无法核实。")])
        self.assertIn("web-research", self.delegations[0])
        self.assertNotIn("knowledge-research", self.delegations[0])
        self.assertTrue(any("知识库" in e["message"] and "不可用" in e["message"] for e in task["events"]))
        self.assertIn("证据缺口", task["chat_reply"])
        self.assertEqual(self.results, [])
        self.knowledge.assert_not_called()
        self.web.assert_not_called()
        self.database.assert_not_called()

    def test_configured_knowledge_service_has_no_chat(self):
        self.knowledge.return_value = []
        task = self.run_task("只查知识库的零售口径", [
            call("task", "delegate", description="核对口径", subagent_type="knowledge-research"),
            call("search_knowledge", "search", question="什么是国内零售？"),
            AIMessage(content="缺少知识库证据。"),
            AIMessage(content="# 口径\n\n缺少知识库证据。"),
        ])
        self.assertEqual([name for name, _ in self.results], ["search_knowledge", "task"])
        self.assertTrue(any(e.get("tool") == "search_knowledge" and e.get("phase") == "failed" for e in task["events"]))
        self.knowledge.assert_called_once()
        self.database.assert_not_called()
        self.web.assert_not_called()

    def test_legacy_selection_does_not_filter_experts(self):
        self.run_task("按公开月报复核", [
            call("task", "delegate", description="查公开月报", subagent_type="web-research"),
            call("search_web", "web", query="月报"),
            AIMessage(content="公开样例 [[E1]]"),
            AIMessage(content="# 月报\n\n已核实。"),
        ], sources=["database"])
        self.web.assert_called_once()

    def test_chat_reply_rejects_invented_numbers_and_preserves_gap(self):
        task = ResearchTask("task", "session")
        settings = replace(self.settings, deepseek_key="fixture")
        model = AsyncMock()
        model.ainvoke.side_effect = [AIMessage(content=text) for text in (
            "我核对完了。公开资料仍缺证据。",
            "我核对了 99 条记录。公开资料仍缺证据。",
        )]
        with patch("app.services.reports.create_llm", return_value=model):
            actual = [asyncio.run(build_chat_reply(task, "# 报告\n公开资料证据不足。", ["原文摘录"], settings))
                      for _ in range(2)]
        self.assertEqual(actual, [
            "我核对完了。公开资料仍缺证据。",
            "我把研报整理好了。证据缺口已在报告里标出。摘要和全文都可以查看。",
        ])
        self.assertIn("原文摘录", model.ainvoke.call_args.args[0][-1][1])
