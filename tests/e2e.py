"""Run the production API against a scripted model and external search fixtures."""

import argparse
import json
import os
from contextlib import nullcontext
from unittest.mock import patch
from uuid import uuid4

import httpx
import uvicorn
from fastapi.testclient import TestClient
from pypdf import PdfReader
from tavily import TavilyClient

from app.history import TaskHistory
from app.services.reply_extras import FALLBACK_FOLLOW_UPS
from app.tools.ragflow import TimedRAGFlow
from tests.e2e_fixtures import AUTH_HEADERS, TEST_PUBLIC_URL, TEST_ROOT, KnowledgeFixture, make_app, make_fixtures
from tests.e2e_mineru import mineru_test_transport


def receive_until_draft(ws):
    while True:
        frame = ws.receive_json()
        assert frame["state"] in {"queued", "running"}, frame["state"]
        if frame.get("draft"):
            return frame


def complete_streamed_task(client, task):
    with client.websocket_connect(f"/ws/{task['id']}") as ws:
        frame = ws.receive_json()
        while not any(event["kind"] == "tool_result" for event in frame["events"]):
            assert frame["state"] in {"queued", "running"} and "draft" not in frame
            frame = ws.receive_json()
        assert "draft" not in frame
        first = receive_until_draft(ws)["draft"]
    with client.websocket_connect(f"/ws/{task['id']}") as ws:
        frame = receive_until_draft(ws)
        assert frame["draft"].startswith(first)
        assert all("draft" not in event for event in frame["events"])
        while frame["state"] in {"queued", "running"}:
            assert "```scope-check" not in frame.get("draft", "") and not frame["markdown"]
            frame = ws.receive_json()
    assert frame["state"] == "completed" and "draft" not in frame
    assert frame["chat_reply"] and frame["chat_reply"] not in frame["markdown"]
    print("PASS: source result then draft then completed. A fresh socket resumes the same draft.")
    return frame


def verify_draft_edit_and_recall(client):
    first = client.post("/api/tasks", data={"question": "取消测试：待修改"}).json()
    with client.websocket_connect(f"/ws/{first['id']}") as ws:
        receive_until_draft(ws)
        edited = client.post("/api/tasks", data={
            "question": "取消测试：编辑重发", "session_id": first["session_id"], "edit_task_id": first["id"],
        }).json()
    assert edited["replaced_id"] == first["id"] and "draft" not in edited
    assert client.get(f"/api/tasks/{first['id']}").status_code == 404
    with client.websocket_connect(f"/ws/{edited['id']}") as ws:
        receive_until_draft(ws)
        assert client.post(f"/api/tasks/{edited['id']}/recall").status_code == 200
    assert client.get(f"/api/tasks/{edited['id']}").status_code == 404
    assert client.get(f"/api/history/{first['session_id']}").status_code == 404
    print("PASS: edit replaces the drafting turn; recall removes the replacement and its draft")


def run_api():
    data_dir = TEST_ROOT / f"history-{uuid4().hex}"
    with TestClient(make_app(data_dir), headers=AUTH_HEADERS) as client:
        assert client.get("/api/health?detail=1").json()["services"]["deepseek"]
        assert client.post("/api/tasks", data={"question": "  "}).status_code == 422
        response = client.post(
            "/api/tasks", data={"question": "生成 2026 年 10 月国内零售销量持久化测试研报", "reply_style": "friendly"},
            files=[("files", (name, (TEST_ROOT / name).read_bytes()))
                   for name in ("样例.docx", "扫描样例.pdf", "销量.xlsx")],
        )
        assert response.status_code == 202, response.text
        task = complete_streamed_task(client, response.json())
        assert task["state"] == "completed", task
        assert task["reply_style"] == "friendly" and task["chat_reply"].startswith("这份我整理好啦。")
        assert task["reply_points"][:2] == ["已核对附件与业务数据库的销量。", "统计口径有差异，数值分别列示。"]
        assert "口径存在差异" in task["reply_caveat"]
        assert task["reply_follow_ups"] == list(FALLBACK_FOLLOW_UPS)
        calls = [event["tool"] for event in task["events"] if event["kind"] == "tool"]
        assert calls == [
            "search_web", "lookup_monthly_sales", "search_knowledge",
            "read_uploaded_file", "read_uploaded_file", "read_uploaded_file",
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
        follow_up = client.post("/api/tasks", data={
            "question": "请复核", "session_id": task["session_id"], "reply_style": "professional",
        })
        assert follow_up.status_code == 202, follow_up.text
        follow_up_task = follow_up.json()
        with client.websocket_connect(f"/ws/{follow_up_task['id']}") as ws:
            while follow_up_task["state"] in {"queued", "running"}:
                follow_up_task = ws.receive_json()
        assert follow_up_task["state"] == "completed" and "已复核" in follow_up_task["markdown"], follow_up_task
        assert follow_up_task["reply_style"] == "professional"
        assert follow_up_task["chat_reply"].startswith("我已完成研报整理。")
        assert urls[1] in follow_up_task["markdown"]
        assert not any(event["kind"] == "tool" for event in follow_up_task["events"])
        answer = client.post("/api/tasks", data={
            "question": "毛利率是什么意思", "session_id": task["session_id"],
        }).raise_for_status().json()
        with client.websocket_connect(f"/ws/{answer['id']}") as ws:
            while answer["state"] in {"queued", "running"}:
                answer = ws.receive_json()
        assert answer["state"] == "completed" and answer["mode"] == "answer" and answer["chat_reply"]
        assert answer["reply_points"] == ["营业收入扣除营业成本可得毛利。", "用毛利除以营业收入得到毛利率。"]
        assert "证据缺口" in answer["reply_caveat"]
        assert answer["reply_follow_ups"] == list(FALLBACK_FOLLOW_UPS)
        assert not answer["files"]
        cancel = client.post("/api/tasks", data={"question": "取消测试"}).json()
        blocked = client.post("/api/tasks", data={"question": "并发追问", "session_id": cancel["session_id"]})
        assert blocked.status_code == 409
        with client.websocket_connect(f"/ws/{cancel['id']}") as ws:
            assert "取消前的临时草稿" in receive_until_draft(ws)["draft"]
            cancelled = client.post(f"/api/tasks/{cancel['id']}/cancel").json()
            assert cancelled["state"] == "cancelled" and "draft" not in cancelled
        assert client.get(f"/api/tasks/{cancel['id']}/files/report.pdf").status_code == 404
        verify_draft_edit_and_recall(client)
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
        assert [turn["task"]["id"] for turn in turns] == [task["id"], follow_up_task["id"], answer["id"]]
        assert turns[2]["task"] == answer
        assert turns[0]["question"] == "生成 2026 年 10 月国内零售销量持久化测试研报"
        assert all("timeRange" not in turn and "sources" not in turn for turn in turns)
        assert turns[0]["attachments"] == ["样例.docx", "扫描样例.pdf", "销量.xlsx"]
        persisted = restarted.get(f"/api/tasks/{task['id']}").json()
        assert persisted == turns[0]["task"] == task
        assert turns[1]["task"]["reply_style"] == "professional"
        assert {item["url"] for item in persisted["evidence"].values()} == set(urls)
        assert conversations[1]["turns"][0]["task"]["state"] == "cancelled"
        assert "draft" not in conversations[1]["turns"][0]["task"]
        assert not (data_dir / cancel["session_id"] / cancel["id"] / "report.md").exists()
        path = f"/api/tasks/{task['id']}/files"
        for filename in ("report.md", "report.pdf"):
            assert restarted.get(f"{path}/{filename}", params={"session_id": task["session_id"]}).status_code == 200
            assert restarted.get(f"{path}/{filename}").status_code == 200
            assert restarted.get(f"{path}/{filename}", params={"session_id": cancel["session_id"]}).status_code == 404
        assert restarted.get(f"{path}/0.docx", params={"session_id": task["session_id"]}).status_code == 404
        assert restarted.get(urls[1]).status_code == restarted.get(urls[2]).status_code == 200
    print("PASS: Specialists, uploads, citations, exports, follow-up, cancellation and SQLite history without drafts")
    print("PASS: Friendly and professional reply styles are saved independently across follow-up and restart")
    print("PASS: Research and direct answer reply extras use verified-body fallbacks and survive restart")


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
        patch.dict(os.environ, {"STREAM_DRAFT": "1"}),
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
