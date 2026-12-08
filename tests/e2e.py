"""Run the production API against a scripted model and external search fixtures."""

import argparse
import asyncio
import json
import os
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import uvicorn
from docx import Document
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from pypdf import PdfReader
from tavily import TavilyClient

from app.config import ROOT, Settings
from app.main import create_app
from app.research import TimedRAGFlow, build_agent

TEST_ROOT = ROOT / ".integration-check" / "e2e"


class Model(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self.bind(**kwargs)

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        last = messages[-1]
        if "取消测试" in last.text:
            await asyncio.sleep(8)
        if isinstance(last, ToolMessage):
            expected = {
                "search_web": "公开样例",
                "search_knowledge": "口径为国内零售",
                "read_uploaded_file": "口径 173" if last.tool_call_id == "read-word" else "25",
                "lookup_monthly_sales": "2400" if os.getenv("RESEARCH_TEST_MYSQL_PASSWORD") else None,
            }.get(last.name)
            if expected:
                assert expected in last.text, f"{last.name} did not return fixture data"
        return self._generate(messages, stop, **kwargs)


def call(name, call_id, **args):
    return AIMessage(content="", tool_calls=[{"name": name, "id": call_id, "args": args}])


def factory(settings, checkpointer):
    responses = [
        call("task", "delegate", description="查询公开信息", subagent_type="web-research"),
        call("search_web", "search", query="示例月报"),
        AIMessage(content="公开资料测试结果"),
        call("task", "ask-db", description="查询 2026 年 10 月销量", subagent_type="database-research"),
        call("lookup_monthly_sales", "query", start_month="2026-10", end_month="2026-10"),
        AIMessage(content="业务表格测试结果"),
        call("task", "ask-rag", description="查询销量口径", subagent_type="knowledge-research"),
        call("search_knowledge", "retrieve", question="销量口径是什么？"),
        AIMessage(content="知识库测试结果"),
        call("read_uploaded_file", "read-word", filename="样例.docx"),
        call("read_uploaded_file", "read-excel", filename="销量.xlsx"),
        AIMessage(content="# 联调样例研报\n\n统计口径见附件。\n\n| 月份 | 销量 |\n|---|---:|\n| 10 月 | 42 |"),
        AIMessage(content="# 追问结果\n\n已复核。"),
    ]
    return build_agent(settings, checkpointer, model=Model(responses=responses))


class KnowledgeFixture:
    id = "fixture"
    content = "口径为国内零售。"
    reference = []

    def create_session(self, _name):
        return self

    def ask(self, **_options):
        yield self

    def delete_sessions(self, _ids):
        pass


def make_app():
    TEST_ROOT.mkdir(parents=True, exist_ok=True)
    settings = replace(
        Settings.load(), deepseek_key="fixture", tavily_key="fixture",
        ragflow_key="fixture", ragflow_url="http://fixture.invalid",
        mysql_port=int(os.getenv("RESEARCH_TEST_MYSQL_PORT", "3307")),
        mysql_user=os.getenv("RESEARCH_TEST_MYSQL_USER", "research_reader"),
        mysql_password=os.getenv("RESEARCH_TEST_MYSQL_PASSWORD", ""),
    )
    return create_app(data_dir=TEST_ROOT / "data", agent_factory=factory, settings=settings)


def make_fixtures():
    TEST_ROOT.mkdir(parents=True, exist_ok=True)
    word = Document()
    word.add_heading("国内零售统计口径", 0)
    word.add_paragraph("新能源汽车月度简报")
    word.add_table(rows=1, cols=1).cell(0, 0).text = "口径 173"
    word.save(TEST_ROOT / "样例.docx")
    pd.DataFrame({"销量": [17, 25]}).to_excel(TEST_ROOT / "销量.xlsx", index=False)


def run_api():
    with TestClient(make_app()) as client:
        assert client.get("/api/health").json()["services"]["deepseek"]
        with (TEST_ROOT / "样例.docx").open("rb") as word, (TEST_ROOT / "销量.xlsx").open("rb") as excel:
            response = client.post(
                "/api/tasks", data={"question": "生成样例研报", "sources": ["web", "database", "knowledge"]},
                files=[("files", ("样例.docx", word)), ("files", ("销量.xlsx", excel))],
            )
        assert response.status_code == 202, response.text
        task = response.json()
        with client.websocket_connect(f"/ws/{task['id']}") as ws:
            while task["state"] in {"queued", "running"}:
                task = ws.receive_json()
        assert task["state"] == "completed", task
        assert {name for name in ("web-research", "database-research", "knowledge-research", "read_uploaded_file")
                if any(name in event["message"] for event in task["events"])} == {
                    "web-research", "database-research", "knowledge-research", "read_uploaded_file"}
        markdown = client.get(f"/api/tasks/{task['id']}/files/report.md")
        pdf = client.get(f"/api/tasks/{task['id']}/files/report.pdf")
        assert markdown.status_code == pdf.status_code == 200
        assert "42" in markdown.text and pdf.content.startswith(b"%PDF-")
        pdf_path = TEST_ROOT / "data" / task["session_id"] / task["id"] / "report.pdf"
        text = PdfReader(pdf_path).pages[0].extract_text()
        assert "联调样例研报" in text and "42" in text
        structure = pdf_path.parents[1] / "uploads" / task["id"] / "0.docx.structure.json"
        assert "口径 173" in json.dumps(json.loads(structure.read_text(encoding="utf-8")), ensure_ascii=False)
        follow_up = client.post("/api/tasks", data={"question": "请复核", "session_id": task["session_id"]})
        assert follow_up.status_code == 202, follow_up.text
        follow_up_task = follow_up.json()
        with client.websocket_connect(f"/ws/{follow_up_task['id']}") as ws:
            while follow_up_task["state"] in {"queued", "running"}:
                follow_up_task = ws.receive_json()
        assert follow_up_task["state"] == "completed" and "已复核" in follow_up_task["markdown"], follow_up_task
        cancel = client.post("/api/tasks", data={"question": "取消测试"}).json()
        blocked = client.post("/api/tasks", data={"question": "并发追问", "session_id": cancel["session_id"]})
        assert blocked.status_code == 409
        assert client.post(f"/api/tasks/{cancel['id']}/cancel").json()["state"] == "cancelled"
        assert client.get(f"/api/tasks/{cancel['id']}/files/report.pdf").status_code == 404
        bad_upload = client.post("/api/tasks", data={"question": "无效附件"}, files={"files": ("bad.exe", b"data")})
        assert bad_upload.status_code == 422
        print("PASS: Three specialist delegations, DOCX and Excel input, WebSocket, both downloads, follow-up and cancellation")


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--serve", action="store_true")
    args.add_argument("--port", type=int, default=8000)
    options = args.parse_args()
    make_fixtures()
    with (
        patch.object(TavilyClient, "search", return_value={"results": [{"title": "Fixture", "url": "https://example.org", "content": "公开样例"}]}),
        patch.object(TimedRAGFlow, "list_chats", return_value=[KnowledgeFixture()]),
    ):
        if options.serve:
            uvicorn.run(make_app(), host="127.0.0.1", port=options.port, log_level="warning")
        else:
            run_api()
