import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient

from app.history import TaskHistory
from tests.e2e import AUTH_HEADERS, make_app


class HistoryPagingTests(TestCase):
    def test_legacy_attachment_origins_are_replaced_in_loaded_reports(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        store = TaskHistory(folder / "history.sqlite3")
        store.start()
        session = "a" * 32
        task_id = "b" * 32
        relative = f"/api/evidence/{session}/{task_id}/0.pdf#page=2"
        legacy = f"http://old-workspace.invalid{relative}"
        external = "https://example.org/evidence"
        markdown = f"[证据 1 · PDF 第 2 页](<{legacy}>)\n[证据 2 · 原文](<{external}>)"
        turn = {"question": "旧报告", "attachments": [], "task": {
            "id": task_id, "session_id": session, "state": "completed", "markdown": markdown,
            "evidence": {"E1": {"url": legacy, "label": "PDF 第 2 页"}, "E2": {"url": external, "label": "原文"}},
        }}
        store.save(turn)
        destination = folder / session / task_id
        destination.mkdir(parents=True)
        (destination / "report.md").write_text(markdown, encoding="utf-8")
        (destination / "report.pdf").touch()
        with TestClient(make_app(folder), headers=AUTH_HEADERS) as client:
            snapshot = client.get(f"/api/tasks/{task_id}").json()
            self.assertEqual(snapshot["evidence"]["E1"]["url"], relative)
            self.assertEqual(snapshot["evidence"]["E2"]["url"], external)
            self.assertIn(f"(<{relative}>)", snapshot["markdown"])
            self.assertEqual(client.get(f"/api/tasks/{task_id}/files/report.md").text, snapshot["markdown"])
        self.assertEqual((destination / "report.md").read_text(encoding="utf-8"), markdown)

    def test_history_uses_wal_and_session_index(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        store = TaskHistory(folder / "history.sqlite3")
        store.start()
        with closing(sqlite3.connect(store.path)) as database:
            self.assertEqual(database.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            plan = database.execute("EXPLAIN QUERY PLAN SELECT id FROM tasks WHERE session_id = ?", ("a",)).fetchall()
            self.assertIn("USING INDEX tasks_session", str(plan))

    def test_pages_by_conversation_and_serves_report_details_separately(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        store = TaskHistory(folder / "history.sqlite3")
        store.start()
        body = "供季度统计使用的历史报告正文。" * 2000
        for session, task_id in (("a", "one"), ("b", "two"), ("a", "three")):
            store.save({"question": task_id, "attachments": [], "task": {
                "id": task_id, "session_id": session, "state": "completed", "markdown": body,
            }})
        with TestClient(make_app(folder), headers=AUTH_HEADERS) as client:
            page = client.get("/api/history", params={"limit": 1, "include_markdown": False})
            conversation, = page.json()["conversations"]
            self.assertEqual(conversation["id"], "a")
            self.assertEqual([turn["task"]["id"] for turn in conversation["turns"]], ["one", "three"])
            self.assertEqual(conversation["turns"][0]["task"]["markdown"], "")
            other = client.get("/api/history", params={"limit": 1, "offset": 1}).json()["conversations"]
            self.assertEqual([item["id"] for item in other], ["b"])
            self.assertEqual(client.get("/api/tasks/three").json()["markdown"], body)
            response = client.get("/api/history", headers={"Accept-Encoding": "gzip"})
            self.assertEqual(len(response.json()["conversations"]), 2)
            self.assertEqual(response.headers["Content-Encoding"], "gzip")
            self.assertLess(int(response.headers["Content-Length"]), len(response.content) // 10)
