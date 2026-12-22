"""Run the production API against a scripted model and external search fixtures."""

import argparse
import asyncio
import io
import json
import os
from contextlib import nullcontext
from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import httpx
import pandas as pd
import uvicorn
from docx import Document
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas
from tavily import TavilyClient

from app.agent.main_agent import build_agent
from app.config import ROOT, Settings
from app.history import TaskHistory
from app.main import create_app
from app.tools.ragflow import TimedRAGFlow

TEST_ROOT = ROOT / ".integration-check" / "e2e"


class Model(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self.bind(**kwargs)

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        last = messages[-1]
        if "取消测试" in last.text:
            await asyncio.sleep(8)
        if last.text.endswith("研究问题：生成 2026 年 10 月国内零售销量持久化测试研报"):
            assert "本轮附件：样例.docx, 扫描样例.pdf, 销量.xlsx" in last.text
            assert "本轮允许使用的来源" not in last.text
        if last.text.endswith("研究问题：请复核"):
            assert "本轮附件：无" in last.text
            assert "会话已有附件：样例.docx, 扫描样例.pdf, 销量.xlsx" in last.text
            assert any("联调样例研报" in message.text for message in messages[:-1])
        if isinstance(last, ToolMessage):
            expected = {
                "search_web": "公开样例",
                "search_knowledge": "口径为国内零售",
                "read_uploaded_file": {
                    "read-word": "口径 173", "read-pdf": "PDF 527", "read-excel": "25",
                }.get(last.tool_call_id),
                "lookup_monthly_sales": "2400",
            }.get(last.name)
            if expected:
                assert expected in last.text, f"{last.name} did not return fixture data"
            if last.name == "search_web":
                assert "[[E1]]" in last.text
            if last.name == "search_knowledge":
                chunk = json.loads(last.text)["references"]["chunks"][0]
                assert chunk["citation"].startswith("[[M")
                assert "2026 年 10 月国内零售量 8000 辆" in chunk["content"]
            if last.tool_call_id == "read-pdf":
                assert "[[E2]] 第 2 页" in last.text
            if last.tool_call_id == "read-excel":
                assert "第 3 行 [[E5]]" in last.text, last.text
        return self._generate(messages, stop, **kwargs)


def call(name, call_id, **args):
    return AIMessage(content="", tool_calls=[{"name": name, "id": call_id, "args": args}])


def factory(settings, checkpointer):
    responses = [
        call("task", "delegate", description="查询公开信息", subagent_type="web-research"),
        call("search_web", "search", query="示例月报"),
        AIMessage(content="公开资料测试结果 [[E1]]",
                  usage_metadata={"input_tokens": 80, "output_tokens": 20, "total_tokens": 100}),
        call("task", "ask-db", description="查询 2026 年 10 月销量", subagent_type="database-research"),
        call("lookup_monthly_sales", "query", start_month="2026-10", end_month="2026-10"),
        AIMessage(content="业务表格测试结果"),
        call("task", "ask-rag", description="查询销量口径", subagent_type="knowledge-research"),
        call("search_knowledge", "retrieve", question="销量口径是什么？"),
        AIMessage(content="知识库测试结果"),
        call("read_uploaded_file", "read-word", filename="样例.docx"),
        call("read_uploaded_file", "read-pdf", filename="扫描样例.pdf"),
        call("read_uploaded_file", "read-excel", filename="销量.xlsx"),
        AIMessage(content=(
            "# 联调样例研报\n\n"
            "**资料来源**：公开资料、业务数据库、知识库\n"
            "**统计口径：** 国内零售，详见附件。\n"
            "**重要局限（请先阅读）**：联调样例。\n"
            "- 只展示一个月的数据。\n\n"
            "## 核心结论\n\n"
            "**销量**：见下表。\n"
            "**口径**：与附件一致。\n\n"
            "公开资料 [[E1]]、扫描件 [[E2]]、原始行 [[E5]]。未知编号 [[E999]]。\n\n"
            "| 月份 | 销量 |\n|---|---:|\n| 10 月 | 42 |\n\n"
            "```scope-check\n"
            '[{"group":"甲车企销量","value":"12000","unit":"辆","period":"2026-10","basis":"全球交付量",'
            '"definition":"全球市场向客户交付的车辆数量","evidence":"E1"},'
            '{"group":"甲车企销量","value":"8000","unit":"辆","period":"2026 年 10 月","basis":"国内零售量",'
            '"definition":"中国境内终端消费者的购车数量","evidence":"E2"}]\n```'
        ), usage_metadata={"input_tokens": 300, "output_tokens": 100, "total_tokens": 400}),
        AIMessage(content="# 追问结果\n\n已复核。[[E2]]"),
    ]
    return build_agent(settings, checkpointer, model=Model(responses=responses))


class KnowledgeFixture:
    id = "fixture"

    @staticmethod
    def complete(path, *, json):
        assert path == "/chat/completions"
        assert json == {
            "chat_id": "fixture",
            "messages": [{"role": "user", "content": "销量口径是什么？"}],
            "store_history_messages": False,
            "stream": False,
        }
        return httpx.Response(200, request=httpx.Request("POST", "http://fixture.invalid"), json={
            "code": 0, "data": {"answer": "口径为国内零售。", "reference": {"chunks": [{
                "document_name": "销量口径手册",
                "content": "2026 年 10 月国内零售量 8000 辆，指中国境内终端消费者的购车数量。",
            }]}},
        })


TEST_TOKEN = "workspace-test-token"
AUTH_HEADERS = {"X-App-Token": TEST_TOKEN}
TEST_PUBLIC_URL = "https://research.invalid"


def make_app(data_dir=TEST_ROOT / "data"):
    TEST_ROOT.mkdir(parents=True, exist_ok=True)
    settings = replace(
        Settings.load(), app_token=TEST_TOKEN, allowed_hosts=("testserver", "localhost", "127.0.0.1"),
        public_base_url=TEST_PUBLIC_URL,
        deepseek_key="fixture", tavily_key="fixture",
        ragflow_key="fixture", ragflow_url="http://fixture.invalid",
        mineru_token="mineru-fixture",
        mysql_port=int(os.getenv("RESEARCH_TEST_MYSQL_PORT", "3307")),
        mysql_user=os.getenv("RESEARCH_TEST_MYSQL_USER", "research_reader"),
        mysql_password=os.getenv("RESEARCH_TEST_MYSQL_PASSWORD") or "fixture",
    )
    return create_app(data_dir=data_dir, agent_factory=factory, settings=settings)


def make_fixtures():
    TEST_ROOT.mkdir(parents=True, exist_ok=True)
    word = Document()
    word.add_heading("国内零售统计口径", 0)
    word.add_paragraph("新能源汽车月度简报")
    word.add_table(rows=1, cols=1).cell(0, 0).text = "口径 173"
    word.save(TEST_ROOT / "样例.docx")
    pdf = Canvas(str(TEST_ROOT / "扫描样例.pdf"))
    pdf.drawString(48, 720, "Cover")
    pdf.showPage()
    pdf.drawString(48, 720, "PDF 527")
    pdf.save()
    pd.DataFrame({"销量": [17, None, 25], "备注": ["正常", "<样例>", "复核"]}).to_excel(
        TEST_ROOT / "销量.xlsx", index=False, sheet_name="原始 销量&"
    )


def mineru_test_transport():
    uploads = {}
    polls = {}

    def respond(request):
        if request.url.host == "mineru.net":
            assert request.headers["Authorization"] == "Bearer mineru-fixture"
        else:
            assert "Authorization" not in request.headers
        if request.url.path == "/api/v4/file-urls/batch":
            assert request.method == "POST"
            body = json.loads(request.content)
            assert body["model_version"] == "vlm"
            file, = body["files"]
            filename = file["name"]
            assert filename in {"样例.docx", "扫描样例.pdf"}
            assert bool(file.get("is_ocr")) == filename.endswith(".pdf")
            batch = f"batch-{len(uploads)}"
            uploads[batch] = filename
            return httpx.Response(200, json={"code": 0, "data": {
                "batch_id": batch, "file_urls": [f"https://storage.example/{batch}"],
            }})
        batch = request.url.path.rsplit("/", 1)[-1]
        filename = uploads[batch]
        if request.url.host == "storage.example":
            assert request.method == "PUT" and "Content-Type" not in request.headers
            assert request.content == (TEST_ROOT / filename).read_bytes()
            assert int(request.headers["Content-Length"]) == len(request.content)
            assert "Transfer-Encoding" not in request.headers
            polls[batch] = 0
            return httpx.Response(200)
        if request.url.host == "mineru.net":
            assert request.method == "GET"
            assert request.url.path == f"/api/v4/extract-results/batch/{batch}"
            polls[batch] += 1
            item = {"state": "running"} if polls[batch] == 1 else {
                "state": "done", "full_zip_url": f"https://cdn.example/{batch}",
            }
            return httpx.Response(200, json={"code": 0, "data": {"extract_result": [item]}})
        assert request.url.host == "cdn.example" and polls[batch] == 2
        text = "口径 173" if filename.endswith(".docx") else (
            "PDF 527。2026 年 10 月国内零售量 8000 辆，指中国境内终端消费者的购车数量。"
        )
        output = io.BytesIO()
        with ZipFile(output, "w") as archive:
            archive.writestr("result/full.md", f"# {text}")
            archive.writestr("result/document_content_list.json", json.dumps(
                [{"type": "text", "text": text, "page_idx": int(filename.endswith(".pdf"))}], ensure_ascii=False
            ))
        return httpx.Response(200, content=output.getvalue())

    return httpx.MockTransport(respond)


def run_api():
    data_dir = TEST_ROOT / f"history-{uuid4().hex}"
    with TestClient(make_app(data_dir), headers=AUTH_HEADERS) as client:
        assert client.get("/api/health?detail=1").json()["services"]["deepseek"]
        assert client.post("/api/tasks", data={"question": "  "}).status_code == 422
        response = client.post(
            "/api/tasks", data={"question": "生成 2026 年 10 月国内零售销量持久化测试研报"},
            files=[("files", (name, (TEST_ROOT / name).read_bytes()))
                   for name in ("样例.docx", "扫描样例.pdf", "销量.xlsx")],
        )
        assert response.status_code == 202, response.text
        task = response.json()
        with client.websocket_connect(f"/ws/{task['id']}") as ws:
            while task["state"] in {"queued", "running"}:
                task = ws.receive_json()
        assert task["state"] == "completed", task
        calls = [event["message"].removeprefix("正在调用 ") for event in task["events"] if event["kind"] == "tool"]
        assert calls == [
            "web-research", "search_web", "database-research", "lookup_monthly_sales",
            "knowledge-research", "search_knowledge", "read_uploaded_file", "read_uploaded_file", "read_uploaded_file",
        ], calls
        markdown = client.get(f"/api/tasks/{task['id']}/files/report.md")
        pdf = client.get(f"/api/tasks/{task['id']}/files/report.pdf")
        assert markdown.status_code == pdf.status_code == 200
        assert "42" in markdown.text and pdf.content.startswith(b"%PDF-")
        exported = markdown.text.replace("\r\n", "\n")
        assert exported == task["markdown"]
        assert task["markdown_normalized"]
        assert (
            "**资料来源**：公开资料、业务数据库、知识库\n\n"
            "**统计口径：** 国内零售，详见附件。\n\n"
            "**重要局限（请先阅读）**：联调样例。\n"
            "- 只展示一个月的数据。"
        ) in exported
        assert "**销量**：见下表。\n**口径**：与附件一致。" in exported
        assert any(event["kind"] == "scope" for event in task["events"])
        assert task["usage"] == {"input_tokens": 380, "output_tokens": 120}
        assert "## 数据口径检查" in exported and "统计口径不一致" in exported
        assert "中国境内终端消费者的购车数量" in exported and "不可直接比较" in exported
        assert "```scope-check" not in exported
        origin = f"/api/evidence/{task['session_id']}/{task['id']}"
        urls = [
            "https://example.org",
            f"{origin}/1.pdf#page=2",
            f"{origin}/2.xlsx?sheet=%E5%8E%9F%E5%A7%8B+%E9%94%80%E9%87%8F%26&row=3",
        ]
        assert all(f"](<{url}>)" in exported for url in urls), exported
        excerpts = [item["excerpt"] for item in task["evidence"].values() if "excerpt" in item]
        assert excerpts and all(0 < len(excerpt) <= 400 for excerpt in excerpts)
        assert "[[E999]]" not in exported and "证据未核实" in exported
        assert client.get(urls[1]).content == (TEST_ROOT / "扫描样例.pdf").read_bytes()
        assert client.get(urls[1]).headers["content-disposition"].startswith("inline")
        row_page = client.get(urls[2])
        assert row_page.status_code == 200 and "第 3 行" in row_page.text and "&lt;样例&gt;" in row_page.text
        assert client.get(urls[2].replace("row=3", "row=21")).status_code == 404
        missing_sheet = urls[2].replace("sheet=%E5%8E%9F%E5%A7%8B+%E9%94%80%E9%87%8F%26", "sheet=Missing")
        assert client.get(missing_sheet).status_code == 404
        assert client.get(f"{origin}/1.pdf.structure.json").status_code == 404
        assert client.get(f"{origin}/1.xlsx?sheet=Sheet1&row=2").status_code == 404
        pdf_path = data_dir / task["session_id"] / task["id"] / "report.pdf"
        pages = PdfReader(pdf_path).pages
        page = pages[0]
        text = page.extract_text()
        assert "联调样例研报" in text and "42" in text
        assert any("数据口径检查" in report_page.extract_text() for report_page in pages)
        links = [ref.get_object()["/A"]["/URI"] for report_page in pages for ref in report_page.get("/Annots", [])]
        assert set(links) == {urls[0], *(TEST_PUBLIC_URL + url for url in urls[1:])}
        fonts = [ref.get_object() for ref in page["/Resources"]["/Font"].values()]
        embedded_fonts = [
            font for font in fonts
            if "/FontDescriptor" in font and "/FontFile2" in font["/FontDescriptor"]
        ]
        assert embedded_fonts, "PDF must embed the font used for Chinese report text"
        structure = pdf_path.parents[1] / "uploads" / task["id"] / "0.docx.structure.json"
        assert "口径 173" in json.dumps(json.loads(structure.read_text(encoding="utf-8")), ensure_ascii=False)
        pdf_structure = structure.with_name("1.pdf.structure.json")
        assert json.loads(pdf_structure.read_text(encoding="utf-8"))[0]["page_idx"] == 1
        follow_up = client.post("/api/tasks", data={"question": "请复核", "session_id": task["session_id"]})
        assert follow_up.status_code == 202, follow_up.text
        follow_up_task = follow_up.json()
        with client.websocket_connect(f"/ws/{follow_up_task['id']}") as ws:
            while follow_up_task["state"] in {"queued", "running"}:
                follow_up_task = ws.receive_json()
        assert follow_up_task["state"] == "completed" and "已复核" in follow_up_task["markdown"], follow_up_task
        assert urls[1] in follow_up_task["markdown"]
        assert not any(event["kind"] == "tool" for event in follow_up_task["events"])
        cancel = client.post("/api/tasks", data={"question": "取消测试"}).json()
        blocked = client.post("/api/tasks", data={"question": "并发追问", "session_id": cancel["session_id"]})
        assert blocked.status_code == 409
        assert client.post(f"/api/tasks/{cancel['id']}/cancel").json()["state"] == "cancelled"
        assert client.get(f"/api/tasks/{cancel['id']}/files/report.pdf").status_code == 404
        bad_upload = client.post("/api/tasks", data={"question": "无效附件"}, files={"files": ("bad.exe", b"data")})
        assert bad_upload.status_code == 422
    # Simulate a persisted running snapshot left by an abrupt shutdown.
    interrupted = "f" * 32
    store = TaskHistory(data_dir / "history.sqlite3")
    store.save({"question": "中断测试", "sources": ["web"], "timeRange": "上月", "attachments": [], "task": {
        "id": interrupted, "session_id": interrupted, "state": "running", "events": [],
        "markdown": "", "files": [], "evidence": {},
    }})
    with TestClient(make_app(data_dir), headers=AUTH_HEADERS) as restarted:
        assert (data_dir / "history.sqlite3").is_file()
        conversations = restarted.get("/api/history?include_markdown=1").json()["conversations"]
        assert [item["id"] for item in conversations] == [interrupted, cancel["session_id"], task["session_id"]]
        assert conversations[0]["turns"][0]["task"]["events"][-1]["message"] == "服务已重启，任务中断。"
        assert conversations[0]["turns"][0]["timeRange"] == "上月"
        assert conversations[0]["turns"][0]["sources"] == ["web"]
        assert restarted.get(f"/api/tasks/{interrupted}").json()["state"] == "failed"
        turns = conversations[2]["turns"]
        assert [turn["task"]["id"] for turn in turns] == [task["id"], follow_up_task["id"]]
        assert turns[0]["question"] == "生成 2026 年 10 月国内零售销量持久化测试研报"
        assert all("timeRange" not in turn and "sources" not in turn for turn in turns)
        assert turns[0]["attachments"] == ["样例.docx", "扫描样例.pdf", "销量.xlsx"]
        persisted = restarted.get(f"/api/tasks/{task['id']}").json()
        assert persisted == turns[0]["task"] == task
        assert {item["url"] for item in persisted["evidence"].values()} == set(urls)
        assert conversations[1]["turns"][0]["task"]["state"] == "cancelled"
        path = f"/api/tasks/{task['id']}/files"
        for filename in ("report.md", "report.pdf"):
            assert restarted.get(f"{path}/{filename}", params={"session_id": task["session_id"]}).status_code == 200
            assert restarted.get(f"{path}/{filename}").status_code == 200
            assert restarted.get(f"{path}/{filename}", params={"session_id": cancel["session_id"]}).status_code == 404
        assert restarted.get(f"{path}/0.docx", params={"session_id": task["session_id"]}).status_code == 404
        assert restarted.get(urls[1]).status_code == restarted.get(urls[2]).status_code == 200
    print("PASS: Specialists, uploads, citations, exports, follow-up, cancellation and SQLite history after restart")


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--serve", action="store_true")
    args.add_argument("--port", type=int, default=8000)
    options = args.parse_args()
    make_fixtures()
    async_client = httpx.AsyncClient
    mineru_transport = mineru_test_transport()
    real_database = bool(os.getenv("RESEARCH_TEST_MYSQL_PASSWORD"))
    database = nullcontext() if real_database else patch("app.tools.mysql.MySQLConnectionPool")
    with (
        database as connect,
        patch("app.documents.mineru_cloud.AsyncClient", side_effect=lambda **kwargs: async_client(
            transport=mineru_transport, **kwargs
        )),
        patch.object(TavilyClient, "search", return_value={"results": [{
            "title": "Fixture", "url": "https://example.org",
            "content": "公开样例：2026-10 全球交付量 12,000 辆，指全球市场向客户交付的车辆数量。",
        }]}),
        patch.object(TimedRAGFlow, "list_chats", return_value=[KnowledgeFixture()]),
        patch.object(TimedRAGFlow, "post", side_effect=KnowledgeFixture.complete),
    ):
        if connect is not None:
            connection = connect.return_value.get_connection.return_value
            cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = [
                {"period": "2026-10", "segment": "样例", "units": 2400, "scope": "国内零售"},
            ]
        if options.serve:
            uvicorn.run(make_app(), host="127.0.0.1", port=options.port, log_level="warning")
        else:
            run_api()
