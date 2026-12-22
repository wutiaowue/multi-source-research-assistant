import asyncio
import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.agent.main_agent import build_agent
from app.config import Settings
from app.evidence import current_evidence
from app.main import create_app
from app.services.context import attachments, current_task
from tests.e2e import AUTH_HEADERS, TEST_TOKEN, call


class MessageActionTests(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        started = self.started = Event()
        stopped = self.stopped = Event()
        observed = self.observed = {}

        class Model(FakeMessagesListChatModel):
            def bind_tools(self, tools, **kwargs):
                return self.bind(**kwargs)

            async def _agenerate(self, messages, **kwargs):
                question = current_task.get().question
                observed[question] = (
                    [m.text for m in messages], dict(attachments.get()), dict(current_evidence.get().materials),
                )
                if question == "进行中":
                    if not isinstance(messages[-1], ToolMessage):
                        read = call("read_uploaded_file", "read", filename="记录.txt")
                        return ChatResult(generations=[ChatGeneration(message=read)])
                    started.set()
                    try:
                        await asyncio.sleep(20)
                    finally:
                        stopped.set()
                return ChatResult(generations=[ChatGeneration(message=AIMessage(content="# 结果\n\n已完成"))])

        def factory(settings, checkpointer):
            return build_agent(settings, checkpointer, model=Model(responses=[]))

        self.factory = factory
        self.client = self.enterContext(self.browser())

    def browser(self):
        settings = replace(Settings.load(), app_token=TEST_TOKEN, allowed_hosts=("testserver",))
        app = create_app(data_dir=self.folder, agent_factory=self.factory, settings=settings)
        return TestClient(app, headers=AUTH_HEADERS)

    def submit(self, question, session_id=None, attachment=None, **fields):
        if session_id:
            fields["session_id"] = session_id
        files = {"files": ("记录.txt", attachment.encode())} if attachment else None
        response = self.client.post("/api/tasks", data={"question": question, **fields}, files=files)
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()

    def complete(self, task):
        with self.client.websocket_connect(f"/ws/{task['id']}") as ws:
            while task["state"] in {"queued", "running"}:
                task = ws.receive_json()
        self.assertEqual(task["state"], "completed", task)
        return task

    def pending(self, session_id=None):
        task = self.submit("进行中", session_id, "新附件正文")
        self.assertTrue(self.started.wait(6))
        return task

    def history(self):
        return self.client.get("/api/history").json()["conversations"]

    def test_edit_in_progress_uses_finished_read_and_replaces_one_turn(self):
        old = self.pending()
        sid = old["session_id"]
        bad = self.client.post("/api/tasks", data={"question": " ", "session_id": sid, "edit_task_id": old["id"]})
        self.assertEqual(bad.status_code, 422)
        self.assertFalse(self.stopped.is_set())
        new = self.submit("修改后", sid, edit_task_id=old["id"])
        self.assertTrue(self.stopped.is_set())
        self.assertEqual(new["replaced_id"], old["id"])
        self.complete(new)
        messages, files, materials = self.observed["修改后"]
        self.assertIn("新附件正文", "".join(messages))
        self.assertIn("M1", materials)
        self.assertIn("记录.txt", files)
        turn, = self.history()[0]["turns"]
        self.assertEqual(turn["question"], "修改后")
        self.assertEqual(turn["attachments"], ["记录.txt"])

    def test_recall_follow_up_rewinds_context_and_same_name_file(self):
        first = self.complete(self.submit("原问题", attachment="原附件"))
        sid = first["session_id"]
        pending = self.pending(sid)
        response = self.client.post(f"/api/tasks/{pending['id']}/recall")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.stopped.is_set())
        self.assertEqual([t["task"]["id"] for t in self.history()[0]["turns"]], [first["id"]])
        self.complete(self.submit("继续", sid))
        messages, files, materials = self.observed["继续"]
        self.assertIn("原问题", "".join(messages))
        self.assertNotIn("进行中", "".join(messages))
        self.assertNotIn("新附件正文", "".join(messages))
        self.assertEqual(files["记录.txt"].read_text(encoding="utf8"), "原附件")
        self.assertFalse(materials)

    def test_recall_first_then_restore_file(self):
        first = self.pending()
        self.assertEqual(self.client.post(f"/api/tasks/{first['id']}/recall").status_code, 200)
        self.assertEqual(self.history(), [])
        self.complete(self.submit("再次发送", restore_task_id=first["id"], retained_files=["记录.txt"]))
        self.assertIn("记录.txt", self.observed["再次发送"][1])

    def test_history_attachment_reuse_preserves_the_selected_version_and_edits(self):
        first = self.complete(self.submit("第一版", attachment="原附件"))
        sid = first["session_id"]
        self.complete(self.submit("第二版", sid, attachment="新版附件"))
        reference = json.dumps([{"task_id": first["id"], "name": "记录.txt"}])
        with self.browser() as restarted:
            self.client = restarted
            reused = self.complete(self.submit("复用旧版", sid, reuse_files=reference))
            self.assertEqual(self.observed["复用旧版"][1]["记录.txt"].read_text(encoding="utf8"), "原附件")
            self.assertEqual(self.history()[0]["turns"][-1]["attachments"], ["记录.txt"])
            self.complete(self.submit("编辑复用", sid, edit_task_id=reused["id"]))
            self.assertEqual(self.observed["编辑复用"][1]["记录.txt"].read_text(encoding="utf8"), "原附件")

    def test_history_attachment_reuse_requires_a_stored_file_from_the_target_session(self):
        first = self.complete(self.submit("来源", attachment="原附件"))
        other = self.complete(self.submit("另一会话"))
        sid = first["session_id"]
        reference = {"task_id": first["id"], "name": "记录.txt"}
        for target, name, status in (
            (other["session_id"], "记录.txt", 409), (sid, "没有的附件.txt", 409), (None, "记录.txt", 422),
        ):
            with self.subTest(target=target, name=name):
                data = {"question": "不应发送", "reuse_files": json.dumps([{**reference, "name": name}])}
                if target:
                    data["session_id"] = target
                self.assertEqual(self.client.post("/api/tasks", data=data).status_code, status)
        (self.folder / sid / "uploads" / first["id"] / "0.txt").unlink()
        response = self.client.post("/api/tasks", data={
            "question": "文件已移除", "session_id": sid, "reuse_files": json.dumps([reference]),
        })
        self.assertEqual(response.status_code, 409)
        self.assertEqual(sum(len(item["turns"]) for item in self.history()), 2)

    def test_history_attachment_reuse_can_mix_with_uploads_and_respects_quota(self):
        first = self.complete(self.submit("来源", attachment="abcd"))
        sid = first["session_id"]
        data = {"question": "混合附件", "session_id": sid, "reuse_files": json.dumps([
            {"task_id": first["id"], "name": "记录.txt"},
        ])}
        file = {"files": ("补充.md", b"new")}
        with patch("app.api.tasks.MAX_SESSION_UPLOAD_BYTES", 7):
            rejected = self.client.post("/api/tasks", data=data, files=file)
            self.assertEqual(rejected.status_code, 413)
        self.assertEqual([item.name for item in (self.folder / sid / "uploads").iterdir()], [first["id"]])
        self.assertEqual(len(self.history()[0]["turns"]), 1)
        accepted = self.client.post("/api/tasks", data=data, files=file)
        self.assertEqual(accepted.status_code, 202, accepted.text)
        self.complete(accepted.json())
        files = self.observed["混合附件"][1]
        self.assertEqual(files["记录.txt"].read_bytes(), b"abcd")
        self.assertEqual(files["补充.md"].read_bytes(), b"new")

    def test_edit_cannot_interrupt_a_different_turn_or_session(self):
        other = self.complete(self.submit("另一会话"))
        first = self.complete(self.submit("首问"))
        pending = self.pending(first["session_id"])
        for original, status in [(other, 404), (first, 409)]:
            response = self.client.post("/api/tasks", data={
                "question": "不应发送", "session_id": pending["session_id"], "edit_task_id": original["id"],
            })
            self.assertEqual(response.status_code, status)
        self.assertFalse(self.stopped.is_set())
        self.assertEqual(self.client.post(f"/api/tasks/{pending['id']}/recall").status_code, 200)

    def test_finished_edit_and_timestamp_survive_restart(self):
        sent = self.submit("原问题", attachment="原附件")
        self.assertIsNotNone(datetime.fromisoformat(sent["sent_at"]).tzinfo)
        first = self.complete(sent)
        self.assertEqual(first["sent_at"], sent["sent_at"])
        self.assertEqual(self.client.post(f"/api/tasks/{first['id']}/recall").status_code, 409)
        with self.browser() as restarted:
            self.client = restarted
            new = self.submit("修改后", first["session_id"], edit_task_id=first["id"])
            self.assertNotIn("replaced_id", new)
            self.complete(new)
            self.assertEqual(self.observed["修改后"][1]["记录.txt"].read_text(encoding="utf8"), "原附件")
            self.assertEqual([t["question"] for t in self.history()[0]["turns"]], ["原问题", "修改后"])
            self.assertEqual(self.history()[0]["turns"][0]["task"]["sent_at"], first["sent_at"])

    def test_conversation_settings_survive_follow_up_and_restart(self):
        first = self.complete(self.submit("首问"))
        sid = first["session_id"]
        path = f"/api/history/{sid}"
        changes = {"title": "  市场趋势  ", "pinned": True, "group": "行业"}
        self.assertEqual(self.client.patch(path, json=changes).status_code, 200)
        self.complete(self.submit("追问", sid))
        self.assertEqual(self.client.patch(path, json={"archived": True}).status_code, 200)
        with self.browser() as client:
            item, = client.get("/api/history").json()["conversations"]
            self.assertEqual([t["question"] for t in item["turns"]], ["首问", "追问"])
            self.assertEqual(item["title"], "市场趋势")
            self.assertEqual(item["group"], "行业")
            self.assertTrue(item["archived"] and item["pinned"])
            update = client.patch(path, json={"pinned": False, "archived": False, "group": None})
            self.assertEqual(update.status_code, 200)
            item, = client.get("/api/history").json()["conversations"]
            self.assertFalse(item.get("archived") or item.get("pinned") or item.get("group"))
            self.assertEqual(item["title"], "市场趋势")
            self.assertEqual(client.delete(path).status_code, 200)
            self.assertEqual(client.get("/api/history").json()["conversations"], [])

    def test_delete_history_is_scoped_and_blocks_running_tasks(self):
        other = self.complete(self.submit("保留"))
        first = self.complete(self.submit("删除", attachment="保留文件"))
        sid = first["session_id"]
        path = f"/api/history/{sid}"
        for bad in [{"title": "  "}, {"group": "长" * 41}, {"turns": []}, {}]:
            self.assertEqual(self.client.patch(path, json=bad).status_code, 422)
        self.assertEqual(self.client.patch("/api/history/missing", json={"pinned": True}).status_code, 404)
        pending = self.pending(sid)
        self.assertEqual(self.client.delete(path).status_code, 409)
        self.assertEqual(self.client.patch(path, json={"archived": True}).status_code, 409)
        self.assertEqual(self.client.post(f"/api/tasks/{pending['id']}/cancel").status_code, 200)
        self.assertEqual(self.client.delete(path).status_code, 200)
        self.assertEqual(self.client.delete(path).status_code, 404)
        for task in (first, pending):
            self.assertEqual(self.client.get(f"/api/tasks/{task['id']}").status_code, 404)
        response = self.client.post("/api/tasks", data={"session_id": sid, "question": "已删除"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual([c["id"] for c in self.history()], [other["session_id"]])
        self.assertTrue((self.folder / sid / first["id"] / "report.pdf").is_file())
        self.assertTrue((self.folder / sid / "uploads" / first["id"] / "0.txt").is_file())
