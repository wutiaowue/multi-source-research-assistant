import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient

from app.history import TaskHistory
from tests.e2e import AUTH_HEADERS, make_app


class HistoryPagingTests(TestCase):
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
