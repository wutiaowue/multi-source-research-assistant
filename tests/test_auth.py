import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from unittest import TestCase
from unittest.mock import patch

from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient

from app.main import create_app


class AuthTests(TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        with patch.dict(os.environ, {"APP_TOKEN": "test-token", "APP_ALLOWED_HOSTS": "testserver"}):
            app = create_app(data_dir=Path(folder))
        self.client = self.enterContext(TestClient(app))

    def test_health_public_and_workspace_private(self):
        self.assertEqual(self.client.get("/api/health").json(), {"status": "ok"})
        self.assertEqual(self.client.get("/api/health?detail=1").json(), {"status": "ok"})
        private_health = self.client.get("/api/health?detail=1", headers={"X-App-Token": "test-token"})
        self.assertIn("services", private_health.json())
        for path in ("/api/history", "/api/daily", "/api/tasks/id", "/api/evidence/s/t/test.xlsx"):
            self.assertEqual(self.client.get(path).status_code, 401, path)
        self.assertEqual(self.client.post("/api/tasks", data={"question": "test"}).status_code, 401)
        self.assertEqual(self.client.get("/api/history", headers={"X-App-Token": "wrong"}).status_code, 401)
        self.assertEqual(self.client.get("/api/history", headers={"X-App-Token": "test-token"}).status_code, 200)

    def test_browser_cookie_requires_login(self):
        response = self.client.post("/api/session", headers={"X-App-Token": "test-token"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("SameSite=strict", response.headers["set-cookie"])
        self.assertIn("Max-Age=28800", response.headers["set-cookie"])
        self.assertNotIn("test-token", response.headers["set-cookie"])
        self.assertEqual(self.client.get("/api/history").status_code, 200)
        with self.client.websocket_connect("/ws/task", headers={"Origin": "http://testserver"}):
            pass

    def test_session_lifetime_is_enforced_by_the_backend(self):
        issued = int(time())
        with patch("app.api.auth.time", return_value=issued):
            self.client.post("/api/session", headers={"X-App-Token": "test-token"}).raise_for_status()
        with patch("app.api.auth.time", return_value=issued + 28799):
            self.assertEqual(self.client.get("/api/session").status_code, 200)
        with patch("app.api.auth.time", return_value=issued + 28800):
            self.assertEqual(self.client.get("/api/session").status_code, 401)
            self.assertEqual(self.client.get("/api/session", headers={"X-App-Token": "test-token"}).status_code, 200)

    def test_websockets_require_authentication(self):
        for path in ("/ws/task", "/ws/voice/transcribe"):
            with self.assertRaises(WebSocketDisconnect) as rejected:
                with self.client.websocket_connect(path):
                    self.fail(f"Accepted a socket without authentication: {path}")
            self.assertEqual(rejected.exception.code, 1008)

    def test_public_host_requires_proxy_token_before_workspace_auth(self):
        folder = self.enterContext(TemporaryDirectory())
        origin = "https://research.example.com"
        with patch.dict(os.environ, {
            "APP_TOKEN": "test-token", "APP_PROXY_TOKEN": "test-proxy-token",
            "APP_ALLOWED_HOSTS": "research.example.com,localhost", "PUBLIC_BASE_URL": origin,
        }):
            app = create_app(data_dir=Path(folder))
        client = self.enterContext(TestClient(app, base_url=origin))
        workspace = {"X-App-Token": "test-token", "Origin": origin}
        proxy = {"X-Research-Proxy-Token": "test-proxy-token"}

        self.assertEqual(client.get("/api/health").status_code, 403)
        self.assertEqual(client.post("/api/session", headers=workspace).status_code, 403)
        self.assertEqual(client.get("http://localhost/api/health").status_code, 200)
        self.assertEqual(client.get("/api/health", headers=proxy).status_code, 200)
        self.assertEqual(client.get("/api/session", headers=proxy).status_code, 401)
        self.assertIn("Secure", client.post("/api/session", headers=workspace | proxy).headers["set-cookie"])
        socket_url = "wss://research.example.com/ws/task"
        with self.assertRaises(WebSocketDisconnect):
            with client.websocket_connect(socket_url, headers=workspace):
                self.fail("Accepted a socket without the proxy token")
        with client.websocket_connect(socket_url, headers=workspace | proxy):
            pass

    def test_http_boundary_validates_host_and_origin(self):
        headers = {"X-App-Token": "test-token"}
        response = self.client.get("/api/history", headers={**headers, "Host": "other.invalid"})
        self.assertEqual(response.status_code, 400)
        response = self.client.post("/api/tasks", headers={**headers, "Origin": "https://other.invalid"})
        self.assertEqual(response.status_code, 403)
        response = self.client.get("/api/history", headers={**headers, "Origin": str(self.client.base_url)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")

    def test_proxy_upstream_preserves_public_origin_and_requires_both_credentials(self):
        folder = self.enterContext(TemporaryDirectory())
        origin = "https://research.example.com"
        upstream = "https://connector.example.ts.net"
        with patch.dict(os.environ, {
            "APP_TOKEN": "test-token", "APP_PROXY_TOKEN": "test-proxy-token",
            "APP_ALLOWED_HOSTS": "research.example.com,localhost", "PUBLIC_BASE_URL": origin,
            "APP_PROXY_ORIGIN_HOST": "connector.example.ts.net",
        }):
            app = create_app(data_dir=Path(folder))
        client = self.enterContext(TestClient(app, base_url=upstream))
        workspace = {"X-App-Token": "test-token", "Origin": origin}
        proxy = {"X-Research-Proxy-Token": "test-proxy-token"}

        self.assertEqual(client.get("/api/health").status_code, 403)
        self.assertEqual(client.post("/api/session", headers=workspace).status_code, 403)
        self.assertEqual(client.post("/api/session", headers=proxy | {"Origin": origin}).status_code, 401)
        self.assertEqual(client.post("/api/session", headers=workspace | proxy | {"Origin": upstream}).status_code, 403)
        session = client.post("/api/session", headers=workspace | proxy)
        self.assertEqual(session.json(), {"authenticated": True})
        self.assertIn("Secure", session.headers["set-cookie"])
        self.assertEqual(client.get("/api/session", headers=proxy).status_code, 200)
        socket = "wss://connector.example.ts.net/ws/task"
        with client.websocket_connect(socket, headers=proxy | {"Origin": origin}):
            pass
        with self.assertRaises(WebSocketDisconnect):
            with client.websocket_connect(socket, headers={"Origin": origin}):
                self.fail("Accepted a request to the upstream without the proxy token")

    def test_progress_socket_validates_browser_origin(self):
        headers = {"X-App-Token": "test-token", "Origin": "https://other.invalid"}
        with self.assertRaises(WebSocketDisconnect) as rejected:
            with self.client.websocket_connect("/ws/task", headers=headers):
                self.fail("Accepted an untrusted Origin")
        self.assertEqual(rejected.exception.code, 1008)

    def test_missing_resources_have_specific_error_codes(self):
        headers = {"X-App-Token": "test-token"}
        missing_task = self.client.get("/api/tasks/not-found", headers=headers)
        self.assertEqual(missing_task.status_code, 404)
        self.assertEqual(missing_task.json()["code"], "TASK_NOT_FOUND")
        missing_session = self.client.post(
            "/api/tasks", data={"session_id": "not-found", "question": "test"}, headers=headers,
        )
        self.assertEqual(missing_session.status_code, 404)
        self.assertEqual(missing_session.json()["code"], "SESSION_NOT_FOUND")

    def test_missing_workspace_token_is_reported_at_startup_and_login(self):
        folder = self.enterContext(TemporaryDirectory())
        with patch.dict(os.environ, {"APP_TOKEN": "", "APP_ALLOWED_HOSTS": "testserver"}):
            app = create_app(data_dir=Path(folder))
        with self.assertLogs("app.main", level="ERROR") as logs:
            client = self.enterContext(TestClient(app))
        self.assertTrue(any("APP_TOKEN" in message for message in logs.output))
        for response in (client.get("/api/session"), client.post("/api/session")):
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()["code"], "APP_TOKEN_MISSING")
            self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(client.get("/api/health").json(), {"status": "ok"})
        self.assertEqual(client.get("/api/history").status_code, 401)
