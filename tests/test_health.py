from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from mysql.connector import OperationalError

from app.config import Settings
from app.main import create_app


class SourceHealthTests(TestCase):
    def test_only_tavily_health_check_uses_the_explicit_proxy(self):
        folder = self.enterContext(TemporaryDirectory())
        proxy = "http://127.0.0.1:7897"
        settings = replace(
            Settings.load(), app_token="workspace-test", allowed_hosts=("testserver",), mysql_password="",
            tavily_key="private-web", tavily_proxy=proxy, ragflow_url="https://rag.example", ragflow_key="private-rag",
        )
        seen = {}

        def make_client(**options):
            def provider(request):
                seen[request.url.path] = options.copy()
                payload = {"key": {}} if request.url.path == "/usage" else {"code": 0, "data": []}
                return httpx.Response(200, json=payload)

            return httpx.AsyncClient(timeout=options["timeout"], transport=httpx.MockTransport(provider))

        with TestClient(create_app(data_dir=Path(folder), settings=settings)) as client, patch(
            "app.api.health.AsyncClient", side_effect=make_client,
        ):
            response = client.get("/api/health?detail=1&probe=1", headers=self.headers)
        self.assertTrue(response.json()["sources"]["tavily"]["ok"])
        self.assertTrue(response.json()["sources"]["ragflow"]["ok"])
        self.assertEqual(seen["/usage"].get("proxy"), proxy)
        self.assertIs(seen["/usage"].get("trust_env"), False)
        self.assertIsNone(seen["/api/v1/chats"].get("proxy"))
        self.assertIs(seen["/api/v1/chats"].get("trust_env", True), True)

    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        settings = replace(
            Settings.load(), app_token="workspace-test", allowed_hosts=("testserver",),
            mysql_password="private-db", tavily_key="private-web", tavily_proxy=None, mineru_token="private-mineru",
            ragflow_url="https://rag.example", ragflow_key="private-rag",
        )
        self.client = self.enterContext(TestClient(create_app(data_dir=Path(folder), settings=settings)))
        self.headers = {"X-App-Token": "workspace-test"}

    def test_only_authenticated_explicit_refresh_probes_configured_sources(self):
        clock = self.enterContext(patch("app.api.health.monotonic", return_value=10))
        ragflow = httpx.Response(403, text="private provider error")

        def provider(request):
            if request.url.path == "/usage":
                self.assertEqual(request.headers["authorization"], "Bearer private-web")
                if request.extensions["timeout"]["read"] < 3:
                    raise httpx.ReadTimeout("A slow Tavily response timed out", request=request)
                return httpx.Response(200, json={"key": {"usage": 3}})
            self.assertEqual(request.url.path, "/api/v1/chats")
            self.assertEqual(request.extensions["timeout"]["read"], 2)
            self.assertEqual(request.url.params["page_size"], "1")
            self.assertEqual(request.headers["authorization"], "Bearer private-rag")
            return ragflow

        transport = httpx.MockTransport(provider)
        with patch("mysql.connector.connect") as connect, patch(
            "app.api.health.AsyncClient", side_effect=lambda **kwargs: httpx.AsyncClient(transport=transport, **kwargs),
        ) as http:
            url = "/api/health?detail=1"
            self.assertEqual(self.client.get(url + "&probe=1").json(), {"status": "ok"})
            initial = self.client.get(url, headers=self.headers).json()
            connect.assert_not_called()
            http.assert_not_called()
            self.assertIn("deepseek", initial["services"])
            self.assertEqual(initial["sources"]["mysql"], {"configured": True})

            result = self.client.get(url + "&probe=1", headers=self.headers).json()
            sources = result["sources"]
            self.assertTrue(sources["tavily"]["ok"])
            self.assertTrue(sources["mysql"]["ok"])
            self.assertGreaterEqual(sources["mysql"]["latency_ms"], 0)
            self.assertEqual(sources["ragflow"]["error"], "auth")
            self.assertEqual(sources["mineru"], {"configured": True})
            cursor = connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
            cursor.execute.assert_called_once_with("SELECT 1")

            ragflow = httpx.Response(200, json={"code": 0, "data": {"chats": [], "total": 0}})
            connect.side_effect = OperationalError("private-db failure", errno=2003)
            clock.return_value += 30
            failure = self.client.get(url + "&probe=1", headers=self.headers)
            self.assertNotIn("private-", failure.text)
            self.assertTrue(failure.json()["sources"]["ragflow"]["ok"])
            failed = failure.json()["sources"]["mysql"]
            self.assertFalse(failed["ok"])
            self.assertEqual(failed["error"], "connection")
            self.assertTrue(failed["last_failure_at"])
            self.assertEqual(self.client.get(url, headers=self.headers).json()["sources"]["mysql"], failed)

            ragflow = httpx.Response(200, json={"code": 0, "data": []})
            connect.side_effect = None
            clock.return_value += 30
            recovered_sources = self.client.get(url + "&probe=1", headers=self.headers).json()["sources"]
            self.assertTrue(recovered_sources["ragflow"]["ok"])
            recovered = recovered_sources["mysql"]
            self.assertTrue(recovered["ok"])
            self.assertNotIn("error", recovered)
            self.assertEqual(recovered["last_failure_at"], failed["last_failure_at"])

    def test_refreshes_share_one_probe_per_source_until_cache_expires(self):
        clock = self.enterContext(patch("app.api.health.monotonic", return_value=10))
        probes = []

        def provider(request):
            probes.append(request.url.path)
            payload = {"account": {"plan_usage": 3}} if request.url.path == "/usage" else {"code": 0, "data": []}
            return httpx.Response(200, json=payload)

        transport = httpx.MockTransport(provider)
        with patch("mysql.connector.connect") as connect, patch(
            "app.api.health.AsyncClient", side_effect=lambda **kwargs: httpx.AsyncClient(transport=transport, **kwargs),
        ):
            url = "/api/health?detail=1&probe=1"
            results = [self.client.get(url, headers=self.headers).json()["sources"] for _ in range(5)]
            connect.assert_called_once()
            self.assertEqual(sorted(probes), ["/api/v1/chats", "/usage"])
            self.assertTrue(results[0]["tavily"]["ok"])
            self.assertTrue(results[0]["tavily"]["last_probed_at"])
            self.assertTrue(all(item == results[0] for item in results))
            clock.return_value += 30
            self.client.get(url, headers=self.headers).raise_for_status()
            self.assertEqual(connect.call_count, 2)
            self.assertEqual(len(probes), 4)
