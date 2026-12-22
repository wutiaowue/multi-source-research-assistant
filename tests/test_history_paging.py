import json
import random
import sqlite3
import string
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient

from app.history import TaskHistory
from tests.e2e_fixtures import AUTH_HEADERS, make_app


class HistoryPagingTests(TestCase):
    def test_version_one_database_migrates_without_losing_old_turns(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        store = TaskHistory(folder / "history.sqlite3")
        with closing(sqlite3.connect(store.path)) as database, database:
            database.execute("""
                CREATE TABLE tasks (position INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE,
                    session_id TEXT NOT NULL, state TEXT NOT NULL, turn TEXT NOT NULL)
            """)
            database.execute("CREATE TABLE conversation_settings (session_id TEXT PRIMARY KEY, settings TEXT NOT NULL)")
            database.execute("PRAGMA user_version = 1")
            database.execute(
                "INSERT INTO tasks(id, session_id, state, turn) VALUES (?, ?, ?, ?)",
                ("old", "a", "completed",
                 '{"question":"旧问题","task":{"id":"old","session_id":"a","state":"completed","markdown":"旧研报"}}'),
            )
        store.start()
        store.start()
        turn = store.get_turn("old")
        self.assertEqual(turn["task"]["markdown"], "旧研报")
        self.assertEqual(turn["attachments"], [])
        store.save(turn)
        with closing(sqlite3.connect(store.path)) as database:
            self.assertEqual(database.execute("PRAGMA user_version").fetchone()[0], 4)
            self.assertEqual(database.execute("SELECT json_extract(turn, '$.v') FROM tasks").fetchone()[0], 2)

    def test_existing_attachments_are_indexed_once_without_scanning_unreferenced_files(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        store = TaskHistory(folder / "history.sqlite3")
        store.start()
        session = "a" * 32
        storage = "b" * 32
        task = "c" * 32
        uploads = folder / session / "uploads"
        (uploads / storage).mkdir(parents=True)
        (uploads / storage / "0.txt").write_bytes(b"legacy")
        orphan = uploads / ("d" * 32)
        orphan.mkdir()
        (orphan / "0.txt").write_bytes(b"orphan")
        with closing(sqlite3.connect(store.path)) as database, database:
            database.execute("DROP TABLE IF EXISTS uploads")
            database.execute("DROP INDEX IF EXISTS tasks_attachment_storage")
            database.execute("PRAGMA user_version = 2")
            database.execute(
                "INSERT INTO tasks (id, session_id, state, turn) VALUES (?, ?, 'completed', ?)",
                (task, session, json.dumps({
                    "task": {"id": task, "session_id": session, "state": "completed"},
                    "attachments": ["仍存在.txt", "已丢失.txt"], "upload_id": storage, "question": "旧会话",
                })),
            )
        store.start()
        with closing(sqlite3.connect(store.path)) as database:
            rows = database.execute("SELECT upload_id, filename, size FROM uploads").fetchall()
        self.assertEqual([(name, size) for _, name, size in rows], [("仍存在.txt", 6)])
        store.start()
        with closing(sqlite3.connect(store.path)) as database:
            self.assertEqual(database.execute("SELECT upload_id, filename, size FROM uploads").fetchall(), rows)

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

    def test_report_formats_are_downloadable_independently(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        store = TaskHistory(folder / "history.sqlite3")
        store.start()
        session = "a" * 32
        task_id = "b" * 32
        store.save({"question": "导出", "attachments": [], "task": {
            "id": task_id, "session_id": session, "state": "completed", "markdown": "# 导出正文",
            "events": [], "files": ["report.md", "report.pdf"],
        }})
        destination = folder / session / task_id
        destination.mkdir(parents=True)
        with TestClient(make_app(folder), headers=AUTH_HEADERS) as client:
            root = f"/api/tasks/{task_id}/files"
            markdown = client.get(f"{root}/report.md")
            self.assertEqual(markdown.status_code, 200)
            self.assertEqual(markdown.text, "# 导出正文")
            self.assertEqual(markdown.headers["content-type"], "text/markdown; charset=utf-8")
            self.assertEqual(client.get(f"{root}/report.pdf").status_code, 404)
            (destination / "report.pdf").write_bytes(b"%PDF-1.4 downloaded sample")
            self.assertEqual(client.get(f"{root}/report.pdf").status_code, 200)
            (destination / "report.pdf").unlink()
            self.assertEqual(client.get(f"{root}/report.md").text, "# 导出正文")
            self.assertEqual(client.get(f"{root}/report.pdf").status_code, 404)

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
            response = client.get(
                "/api/history", params={"include_markdown": True}, headers={"Accept-Encoding": "gzip"},
            )
            self.assertEqual(len(response.json()["conversations"]), 2)
            self.assertEqual(response.headers["Content-Encoding"], "gzip")
            self.assertLess(int(response.headers["Content-Length"]), len(response.content) // 10)

    def test_initial_page_stays_small_and_older_reports_are_searchable(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        store = TaskHistory(folder / "history.sqlite3")
        store.start()
        rng = random.Random(74)
        for i in range(100):
            body = "".join(rng.choices(string.ascii_letters, k=6000))
            if i == 0:
                body += "旧档唯一搜索词"
            store.save({"question": f"会话 {i}", "attachments": [], "task": {
                "id": f"task-{i}", "session_id": f"session-{i}", "state": "completed",
                "markdown": body, "files": [], "events": [], "evidence": {"old": {"url": "https://example.org" * 100}},
            }})
        with TestClient(make_app(folder), headers=AUTH_HEADERS) as client:
            first = client.get("/api/history", headers={"Accept-Encoding": "gzip"})
            page = first.json()
            expected = [f"session-{i}" for i in range(99, 79, -1)]
            self.assertEqual([item["id"] for item in page["conversations"]], expected)
            self.assertEqual(page["next_offset"], 20)
            self.assertEqual(first.headers["Content-Encoding"], "gzip")
            self.assertLess(int(first.headers["Content-Length"]), 60_000)
            self.assertEqual(page["conversations"][0]["turns"][0]["task"]["markdown"], "")
            second = client.get("/api/history?offset=20").json()
            self.assertEqual(second["conversations"][0]["id"], "session-79")
            self.assertIsNone(client.get("/api/history?offset=80").json()["next_offset"])
            search = client.get("/api/history", params={"q": "旧档唯一搜索词"}).json()
            self.assertEqual([item["id"] for item in search["conversations"]], ["session-0"])
            self.assertIn("旧档唯一搜索词", search["conversations"][0]["search_excerpt"])
            self.assertIn("旧档唯一搜索词", client.get("/api/history/session-0").json()["turns"][0]["task"]["markdown"])
            self.assertEqual(client.get("/api/history/missing").status_code, 404)
