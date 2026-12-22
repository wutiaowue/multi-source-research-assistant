import asyncio
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.e2e import AUTH_HEADERS, TEST_TOKEN


class TaskCapacityTests(TestCase):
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
            with patch("app.services.tasks.TaskService.research", research):
                with TestClient(app, headers=AUTH_HEADERS) as client:
                    try:
                        tasks = [client.post("/api/tasks", data={"question": "研搜"}).json() for _ in range(10)]
                        self.assertTrue(both_running.wait(2))
                        states = [client.get(f"/api/tasks/{task['id']}").json()["state"] for task in tasks]
                        self.assertEqual(states.count("queued"), 8)
                        self.assertEqual(states.count("running"), 2)
                        self.assertEqual(client.post("/api/tasks", data={"question": "超出容量"}).status_code, 429)
                        cancelled = client.post(f"/api/tasks/{tasks[-1]['id']}/cancel")
                        self.assertEqual(cancelled.json()["state"], "cancelled")
                        self.assertNotIn(tasks[-1]["id"], started)
                        self.assertEqual(client.post("/api/tasks", data={"question": "重试"}).status_code, 202)
                    finally:
                        release.set()
