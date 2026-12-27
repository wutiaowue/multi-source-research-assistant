import asyncio
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from openai import APIConnectionError

from app.config import Settings
from app.main import create_app
from app.services.session_state import IDLE_SESSION_SECONDS, RecalledFiles
from app.services.state import ResearchTask, Session
from app.services.tasks import TaskService
from tests.e2e_fixtures import AUTH_HEADERS, TEST_TOKEN


class TaskRetentionTests(IsolatedAsyncioTestCase):
    async def test_model_connection_failure_preserves_web_findings_without_export(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        service = TaskService(directory, Settings.load(), None)
        await self.enterAsyncContext(service.lifespan())
        async def research(_service, task, _session):
            task.web_queries = 20
            task.web_finding = "关键证据未核实：缺少官方统计范围。"
            raise error

        request = httpx.Request("GET", "https://example.org")
        for index, error in enumerate((httpx.ReadTimeout("model timeout"), APIConnectionError(request=request))):
            with self.subTest(error=type(error).__name__):
                task = ResearchTask(f"interrupted-{index}", f"session-{index}")
                with patch("app.services.research_runner.research", research):
                    await service.start(task, Session(task.session_id), {}, None)
                    await task.worker

                result = service.snapshot(task.id)
                self.assertEqual(result["state"], "failed")
                self.assertEqual(result["files"], [])
                self.assertIn("缺少官方统计范围", result["events"][-1]["message"])

    async def test_completed_tasks_are_read_from_history(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        service = TaskService(directory, Settings.load(), None)
        await self.enterAsyncContext(service.lifespan())

        async def research(*args):
            return "报告"

        async def deliver(task, result, *args):
            task.markdown = result
            task.settle("completed", "报告已生成")

        with (
            patch("app.services.research_runner.research", research),
            patch("app.services.research_runner.deliver_report", deliver),
        ):
            for index in range(50):
                task = ResearchTask(str(index), "session")
                session = service.sessions.get(task.session_id) or Session(task.session_id)
                await service.start(task, session, {}, None)
                await task.worker

        self.assertEqual(len(service.tasks), 0)
        self.assertEqual(service.snapshot("0")["markdown"], "报告")
        self.assertEqual(len(service.history.conversations()[0]["turns"]), 50)

    async def test_idle_sessions_and_recalled_files_expire_without_interrupting_running_tasks(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        service = TaskService(directory, Settings.load(), None)
        await self.enterAsyncContext(service.lifespan())
        old = Session("old", touched_at=0)
        busy = Session("busy", current="running", touched_at=0)
        staged = Session("staged", changing=True, touched_at=0)
        recent = Session("recent", touched_at=60)
        service.sessions = {session.id: session for session in (old, busy, staged, recent)}
        service.tasks["running"] = ResearchTask("running", "busy", state="running")
        service.recalled_files["expired"] = RecalledFiles("old", IDLE_SESSION_SECONDS, {})
        service.recalled_files["recent"] = RecalledFiles("recent", IDLE_SESSION_SECONDS + 60, {})
        service.reap_idle(IDLE_SESSION_SECONDS)
        self.assertEqual(set(service.sessions), {"busy", "staged", "recent"})
        self.assertEqual(set(service.recalled_files), {"recent"})
        self.assertIn("running", service.tasks)


class TaskCapacityTests(TestCase):
    def test_upload_quota_applies_across_turns_in_the_same_session(self):
        settings = replace(Settings.load(), app_token=TEST_TOKEN, allowed_hosts=("testserver",))

        async def complete(service, task, _session):
            task.settle("completed", "完成")
            service.history.save(task.turn())

        with TemporaryDirectory() as directory:
            folder = Path(directory)
            app = create_app(data_dir=folder, agent_factory=lambda *_: object(), settings=settings)
            with patch("app.services.tasks.execute", complete):
                with (
                    TestClient(app, headers=AUTH_HEADERS) as client,
                    patch("app.api.task_uploads.MAX_SESSION_UPLOAD_BYTES", 20),
                ):
                    first = client.post("/api/tasks", data={"question": "首次"},
                                        files={"files": ("first.txt", b"a" * 12)})
                    self.assertEqual(first.status_code, 202)
                    task = first.json()
                    with client.websocket_connect(f"/ws/{task['id']}") as socket:
                        self.assertEqual(socket.receive_json()["state"], "completed")
                    second = client.post("/api/tasks", data={"question": "追问", "session_id": task["session_id"]},
                                         files={"files": ("second.txt", b"b" * 9)})
                    self.assertEqual(second.status_code, 413)
                    self.assertEqual([path.read_bytes() for path in folder.rglob("*.txt")], [b"a" * 12])

    def test_upload_rejects_large_requests_and_removes_partial_file(self):
        settings = replace(Settings.load(), app_token=TEST_TOKEN, allowed_hosts=("testserver",))
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            app = create_app(data_dir=folder, agent_factory=lambda *_: object(), settings=settings)
            with TestClient(app, headers=AUTH_HEADERS) as client:
                with patch("app.api.task_uploads.MAX_REQUEST_BYTES", 32):
                    response = client.post("/api/tasks", content=b"0" * 33)
                    self.assertEqual(response.status_code, 413)
                    multipart = b"\r\n" * 24
                    response = client.post("/api/tasks", content=iter([multipart]), headers={
                        "Content-Type": "multipart/form-data; boundary=example",
                    })
                    self.assertEqual(response.status_code, 413)
                with patch("app.api.task_uploads.MAX_FILE_BYTES", 12):
                    response = client.post("/api/tasks", data={"question": "已认证"},
                                           files={"files": ("test.txt", b"0" * 13)})
                    self.assertEqual(response.status_code, 413)
                    self.assertEqual(list(folder.rglob("0.txt")), [])

    def test_submissions_wait_for_slots_and_excess_is_rejected(self):
        both_running = Event()
        release = Event()
        started = []

        async def research(service, task, session):
            started.append(task.id)
            if len(started) == 2:
                both_running.set()
            await asyncio.to_thread(release.wait, 5)
            return "报告"

        settings = replace(Settings.load(), app_token=TEST_TOKEN, allowed_hosts=("testserver",))
        with TemporaryDirectory() as directory:
            app = create_app(data_dir=Path(directory), agent_factory=lambda *_: object(), settings=settings)
            with patch("app.services.research_runner.research", research):
                with TestClient(app, headers=AUTH_HEADERS) as client:
                    try:
                        questions = ["研搜"] * 9 + ["研报🙂" * 20]
                        tasks = [
                            client.post("/api/tasks", data={"question": question}).json() for question in questions
                        ]
                        self.assertTrue(both_running.wait(2))
                        queue_url = "/api/tasks?state=queued,running"
                        response = client.get(queue_url)
                        self.assertEqual(response.status_code, 200)
                        queue = response.json()["tasks"]
                        self.assertEqual([item["id"] for item in queue], [item["id"] for item in tasks])
                        self.assertEqual(sum(item["state"] == "running" for item in queue), 2)
                        self.assertTrue(all(item["sent_at"] for item in queue))
                        expected_questions = [question[:40] for question in questions]
                        self.assertEqual([item["question"] for item in queue], expected_questions)
                        only_waiting = client.get("/api/tasks?state=queued").json()["tasks"]
                        self.assertEqual(len(only_waiting), 8)
                        self.assertEqual(client.get("/api/health?detail=1").json()["active_task_count"], 10)
                        self.assertEqual(client.get("/api/tasks?state=completed").status_code, 422)
                        self.assertEqual(client.get("/api/tasks?state=queued,unknown").status_code, 422)
                        self.assertEqual(client.get(queue_url, headers={"X-App-Token": ""}).status_code, 401)
                        states = [client.get(f"/api/tasks/{task['id']}").json()["state"] for task in tasks]
                        self.assertEqual(states.count("queued"), 8)
                        self.assertEqual(states.count("running"), 2)
                        self.assertEqual(client.post("/api/tasks", data={"question": "超出容量"}).status_code, 429)
                        cancelled = client.post(f"/api/tasks/{tasks[-1]['id']}/cancel")
                        self.assertEqual(cancelled.json()["state"], "cancelled")
                        self.assertEqual(client.get(f"/api/tasks/{tasks[-1]['id']}").json()["state"], "cancelled")
                        self.assertNotIn(tasks[-1]["id"], started)
                        queued_ids = {item["id"] for item in client.get(queue_url).json()["tasks"]}
                        self.assertNotIn(tasks[-1]["id"], queued_ids)
                        self.assertEqual(client.post("/api/tasks", data={"question": "重试"}).status_code, 202)
                    finally:
                        release.set()
