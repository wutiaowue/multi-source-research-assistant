from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient

from app.config import Settings
from app.history import TaskHistory
from app.main import create_app


class DailyUsageTests(TestCase):
    params = {"detail": "1", "usage_start": "2026-12-21T16:00:00Z", "usage_end": "2026-12-22T16:00:00Z"}

    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        settings = replace(Settings.load(), app_token="usage-test", allowed_hosts=("testserver",))
        self.client = self.enterContext(TestClient(create_app(data_dir=folder, settings=settings)))
        self.headers = {"X-App-Token": "usage-test"}
        self.history = TaskHistory(folder / "history.sqlite3")

    def save(self, number, sent_at, usage=None, session_id=None):
        task = {"id": str(number), "session_id": session_id or f"session-{number}", "state": "completed",
                "sent_at": sent_at, "markdown": "# 样例"}
        if usage is not None:
            task["usage"] = usage
        self.history.save({"question": "样例", "task": task, "attachments": []})

    def test_local_window_sums_retained_tasks_across_history_pages(self):
        for index in range(23):
            self.save(index, "2026-12-22T00:00:00+08:00", {"input_tokens": 5, "output_tokens": 7})
        self.save(23, "2026-12-22T23:59:59.999999+08:00", {"input_tokens": 10, "output_tokens": 12}, "session-0")
        self.save(24, "2026-12-21T15:59:59Z", {"input_tokens": 50, "output_tokens": 70})
        self.save(25, "2026-12-22T16:00:00Z", {"input_tokens": 50, "output_tokens": 70})
        self.save(26, "2026-12-22T05:00:00Z")
        self.save(27, "2026-12-22T06:00:00Z", {"input_tokens": 2})
        self.save(28, None, {"input_tokens": 35, "output_tokens": 25})
        self.save(29, "2026-12-22T07:00:00Z", {"input_tokens": 0, "output_tokens": 0})
        response = self.client.get("/api/health", params=self.params, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["usage"], {
            "input_tokens": 125, "output_tokens": 173, "measured_tasks": 25, "missing_tasks": 2,
        })

    def test_usage_is_auth_only_and_requires_a_bounded_window(self):
        self.assertEqual(self.client.get("/api/health", params=self.params).json(), {"status": "ok"})
        self.assertNotIn("usage", self.client.get("/api/health?detail=1", headers=self.headers).json())
        response = self.client.get("/api/health", params=self.params, headers=self.headers)
        self.assertEqual(response.json()["usage"], {
            "input_tokens": 0, "output_tokens": 0, "measured_tasks": 0, "missing_tasks": 0,
        })
        for params in (
            {"detail": "1", "usage_start": self.params["usage_start"]},
            {**self.params, "usage_end": self.params["usage_start"]},
            {**self.params, "usage_end": "2026-12-24T16:00:00Z"},
        ):
            with self.subTest(params=params):
                self.assertEqual(self.client.get("/api/health", params=params, headers=self.headers).status_code, 422)
