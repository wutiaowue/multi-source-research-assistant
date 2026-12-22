from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from tavily import TavilyClient

from app.agent.main_agent import build_agent
from app.config import Settings
from app.main import create_app
from app.tools.ragflow import TimedRAGFlow
from tests.e2e_fixtures import AUTH_HEADERS, TEST_TOKEN, call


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

    def run_task(self, question, responses, *, files=None, **legacy):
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

        def factory(settings, checkpointer):
            return build_agent(settings, checkpointer, model=RecordingModel(responses=responses))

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
                self.assertEqual(task["state"], "completed", task)
                return task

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
        self.web.assert_called_once_with("2026 年 10 月月报", max_results=6, timeout=25)
        self.database.assert_not_called()
        self.knowledge.assert_not_called()

    def test_attachment_only(self):
        self.run_task("只根据附件提炼要点", [
            call("read_uploaded_file", "read", filename="纪要.txt"),
            AIMessage(content="# 纪要\n\n会议定于周三 [[M1]]"),
        ], files={"files": ("纪要.txt", "会议定于周三".encode())})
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
        self.assertTrue(any("未找到可用的 RAGFlow" in e["message"] for e in task["events"]))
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
