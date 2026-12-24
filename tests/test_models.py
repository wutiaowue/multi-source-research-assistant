import json
import os
import socket
from dataclasses import replace
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase, skipIf
from unittest.mock import AsyncMock, Mock, patch

import httpx
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.agent.llm import create_llm, pin_model_request
from app.config import Settings
from app.models import BUILTIN_MODEL, ModelConfig, ModelRegistry, replace_registry_file
from app.services.reports import build_chat_reply
from app.services.state import ResearchTask
from app.services.tasks import TaskService
from tests.message_fixture import MessageFixture

KEY = "fixture-model-key-do-not-output"
CUSTOM = {
    "id": "custom-model", "label": "测试模型", "model": "vendor/custom-v1", "base_url": "https://example.com/v1",
    "api_key": KEY, "context_window": 128000, "supports_thinking": False,
}


class ModelsApiTests(MessageFixture):
    def save(self, **changes):
        with patch("app.api.models.resolve_public_address", return_value="93.184.215.14"):
            return self.client.post("/api/models", json=CUSTOM | changes)

    def test_registry_is_authenticated_and_public_payload_has_no_key(self):
        anonymous = TestClient(self.client.app)
        self.assertEqual(anonymous.get("/api/models").status_code, 401)
        self.assertEqual(self.client.get("/api/models", headers={"origin": "https://example.com"}).status_code, 403)
        response = self.client.get("/api/models")
        self.assertEqual(response.json()["default"], BUILTIN_MODEL)
        self.assertTrue(response.json()["models"][0]["builtin"])
        self.assertNotIn("api_key", response.text)

    def test_add_update_default_and_reload_preserve_secret_without_echo(self):
        response = self.save()
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(KEY, response.text)
        self.assertNotIn("api_key", response.text)
        self.assertTrue(response.json()["models"][-1]["has_key"])
        self.assertEqual(self.save(label="改过的模型", api_key="").status_code, 200)
        response = self.client.post("/api/models/default", json={"id": CUSTOM["id"]})
        self.assertEqual(response.json()["default"], CUSTOM["id"])
        path = self.folder / "models.json"
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["models"][-1]["api_key"], KEY)
        with self.browser() as restarted:
            self.assertEqual(restarted.get("/api/models").json(), response.json())

    @skipIf(os.name == "nt", "Windows enforces an owner-only DACL")
    def test_models_json_is_private_on_posix(self):
        self.assertEqual(self.save().status_code, 200)
        self.assertEqual((self.folder / "models.json").stat().st_mode & 0o777, 0o600)

    def test_invalid_models_do_not_overwrite_registry_or_echo_input(self):
        self.assertEqual(self.save().status_code, 200)
        path = self.folder / "models.json"
        saved = path.read_bytes()
        invalid = [
            {"id": "Invalid"}, {"model": "bad model"}, {"context_window": 1023}, {"context_window": "128000"},
            {"api_key": {"secret": KEY}}, {"base_url": f"https://name:{KEY}@example.com"},
            {"base_url": f"https://example.com/v1?key={KEY}"}, {"base_url": f"https://example.com/#{KEY}"},
            *({"base_url": url} for url in (
                "http://example.com/v1", "https://127.0.0.2", "https://10.0.0.8", "https://172.16.4.2",
                "https://192.168.1.2", "https://169.254.169.254", "https://[::1]", "https://[fc00::1]", "https://[fe80::1]",
                "https://localhost", "https://metadata.google.internal", "https://[::ffff:127.0.0.1]",
            )),
        ]
        for item in invalid:
            with self.subTest(field=next(iter(item))):
                response = self.save(**item)
                self.assertEqual(response.status_code, 422)
                self.assertNotIn(KEY, response.text)
                self.assertEqual(path.read_bytes(), saved)
        private = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.2", 443))]
        with patch("app.models.socket.getaddrinfo", return_value=private):
            self.assertEqual(self.client.post("/api/models", json=CUSTOM).status_code, 422)
        self.assertEqual(path.read_bytes(), saved)

    def test_builtin_and_current_default_protections(self):
        self.assertEqual(self.client.delete(f"/api/models/{BUILTIN_MODEL}").status_code, 403)
        self.assertEqual(self.save(id=BUILTIN_MODEL, base_url="", api_key="").status_code, 422)
        self.assertEqual(self.save(id=BUILTIN_MODEL, model=BUILTIN_MODEL, label="内置模型",
                                   base_url="", api_key="", context_window=24000).status_code, 200)
        self.assertEqual(self.save().status_code, 200)
        self.assertEqual(self.client.post("/api/models/default", json={"id": "unknown"}).status_code, 422)
        self.client.post("/api/models/default", json={"id": CUSTOM["id"]}).raise_for_status()
        self.assertEqual(self.client.delete(f"/api/models/{CUSTOM['id']}").status_code, 409)
        self.client.post("/api/models/default", json={"id": BUILTIN_MODEL}).raise_for_status()
        self.assertEqual(self.client.delete(f"/api/models/{CUSTOM['id']}").status_code, 200)

    def test_task_model_is_fixed_for_explicit_default_and_history(self):
        self.assertEqual(self.client.post("/api/tasks", data={"question": "未知", "model": "bad"}).status_code, 422)
        self.assertEqual(self.history(), [])
        first = self.complete(self.submit("旧模型任务"))
        self.assertEqual(first["model"], BUILTIN_MODEL)
        self.assertEqual(self.save().status_code, 200)
        explicit = self.complete(self.submit("显式模型", model=CUSTOM["id"]))
        self.assertEqual(explicit["model"], CUSTOM["id"])
        self.client.post("/api/models/default", json={"id": CUSTOM["id"]}).raise_for_status()
        current = self.complete(self.submit("新默认", first["session_id"]))
        self.assertEqual(current["model"], CUSTOM["id"])
        self.assertEqual(self.client.get(f"/api/tasks/{first['id']}").json()["model"], BUILTIN_MODEL)

    def test_corrupt_file_uses_builtin_without_logging_contents(self):
        path = self.folder / "models.json"
        path.write_text(KEY, encoding="utf-8")
        registry = ModelRegistry(path, CUSTOM["id"])
        with self.assertLogs("app.models", "WARNING") as logs:
            registry.load()
        self.assertEqual(registry.default, BUILTIN_MODEL)
        self.assertNotIn(KEY, "\n".join(logs.output))

    def test_model_budget_and_provider_validation(self):
        for fields, detail in [
            ({"context_window": 1024, "max_output": 1025}, "最大输出不能大于上下文窗口"),
            ({"context_window": 1024, "compact_threshold": 1025}, "压缩阈值不能大于上下文窗口"),
            ({"provider": "Public provider"}, "提供商格式无效"),
        ]:
            with self.subTest(fields=fields):
                response = self.save(**fields)
                self.assertEqual((response.status_code, response.json()["detail"]), (422, detail))
        self.assertEqual(self.save(context_window=1024, provider="custom", max_output=600,
                                   compact_threshold=600).json()["models"][-1]["compact_threshold"], 600)

    def test_legacy_registry_fills_budget_and_provider_without_rewriting(self):
        path = self.folder / "models.json"
        old = json.dumps({"default": CUSTOM["id"], "models": [CUSTOM | {"context_window": 1024}]})
        path.write_text(old, encoding="utf-8")
        registry = ModelRegistry(path, BUILTIN_MODEL)
        registry.load()
        custom = registry.models[CUSTOM["id"]]
        self.assertEqual((custom.provider, custom.max_output, custom.compact_threshold), ("custom", 1024, 0))
        self.assertEqual(registry.models[BUILTIN_MODEL].max_output, 8192)
        self.assertEqual(path.read_text(encoding="utf-8"), old)

    def discover(self, response, **fields):
        def upstream(request):
            self.assertEqual(request.url.path, "/v1/models")
            self.assertEqual(request.url.host, "93.184.215.14")
            self.assertEqual(request.headers["host"], "example.com")
            self.assertEqual(request.headers["authorization"], f"Bearer {KEY}")
            self.assertEqual(request.extensions["sni_hostname"], "example.com")
            if isinstance(response, Exception):
                raise response
            return response

        payload = {"provider": "custom", "base_url": CUSTOM["base_url"], "api_key": KEY} | fields
        async_client = httpx.AsyncClient

        def client_factory(**kwargs):
            return async_client(**kwargs, transport=httpx.MockTransport(upstream))

        with (
            patch("app.agent.llm.resolve_public_address", return_value="93.184.215.14"),
            patch("app.api.model_discovery.httpx.AsyncClient", side_effect=client_factory),
        ):
            return self.client.post("/api/models/discover", json=payload)

    def test_discover_parses_openai_and_alternate_lists_without_saving(self):
        for payload in ({"data": [{"id": "deepseek-chat", "context_length": 128000, "max_output_tokens": 8192}]},
                        {"models": [{"name": "deepseek-chat", "max_context_length": 128000,
                                     "max_completion_tokens": 8192}, {"id": KEY}]}):
            response = self.discover(httpx.Response(200, json=payload))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"models": [{"id": "deepseek-chat", "context_window": 128000,
                                                           "max_output": 8192}]})
            self.assertNotIn(KEY, response.text)
        self.assertFalse((self.folder / "models.json").exists())

    def test_discover_maps_upstream_errors_without_exposing_body(self):
        for result, code, detail in [
            (httpx.Response(401, text=KEY), 422, "API Key 无效或无权访问该服务"),
            (httpx.Response(403, text=KEY), 422, "API Key 无效或无权访问该服务"),
            (httpx.ReadTimeout(KEY), 502, "无法连接模型服务"),
            (httpx.Response(429, text=KEY), 502, "模型服务返回错误（429）"),
            (httpx.Response(302, headers={"Location": "https://127.0.0.1"}), 502, "模型服务返回错误（302）"),
            (httpx.Response(200, json={"info": KEY}), 502, "该地址未返回 OpenAI 兼容的模型列表"),
        ]:
            with self.subTest(detail=detail):
                response = self.discover(result)
                self.assertEqual((response.status_code, response.json()["detail"]), (code, detail))

    def test_discover_reuses_key_only_for_matching_provider_and_endpoint(self):
        self.assertEqual(self.save(provider="custom").status_code, 200)
        response = self.discover(httpx.Response(200, json={"data": []}), api_key="")
        self.assertEqual(response.json(), {"models": []})
        for fields in ({"provider": "other"}, {"base_url": "https://different.example.com/v1"}):
            response = self.discover(httpx.Response(200, json={"data": []}), api_key="", **fields)
            self.assertEqual((response.status_code, response.json()["detail"]), (422, "请填写 API Key"))

    def test_discover_rejects_bad_urls_dns_and_anonymous_requests(self):
        for url in ("http://example.com/v1", "https://127.0.0.2", "https://metadata.google.internal", "https://[::1]"):
            response = self.discover(httpx.Response(200), base_url=url)
            self.assertEqual(response.status_code, 422)
            self.assertNotIn(KEY, response.text)
        private = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.2", 443))]
        with patch("app.models.socket.getaddrinfo", return_value=private):
            response = self.client.post("/api/models/discover", json={"provider": "custom", "api_key": KEY,
                                                                      "base_url": CUSTOM["base_url"]})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(TestClient(self.client.app).post("/api/models/discover", json={}).status_code, 401)


class ModelTransportTests(TestCase):
    def test_atomic_model_replace_retries_a_transient_permission_error(self):
        source, target = Mock(), Path("models.json")
        source.replace.side_effect = [PermissionError, None]
        with patch("app.models.sleep"):
            replace_registry_file(source, target)
        self.assertEqual(source.replace.call_count, 2)
        source.replace.assert_called_with(target)

    def test_agent_cache_keeps_task_config_when_registry_entry_changes(self):
        config = ModelConfig.model_validate(CUSTOM)
        updated = config.model_copy(update={"context_window": 256000, "model": "vendor/new-v2"})
        def build(settings, checkpointer, *, model):
            return model

        with patch("app.services.tasks.build_agent", side_effect=build) as factory:
            service = TaskService(Path("unused"), Settings.load(), factory)
            service.checkpointer = None
            service.models.models[config.id] = config
            with patch("app.services.tasks.create_llm", side_effect=lambda settings, model: model) as llm:
                self.assertIs(service.agent_for(config.id), config)
                self.assertIs(service.agent_for(config.id), config)
                service.models.models[config.id] = updated
                service.invalidate_model(config.id)
                self.assertIs(service.agent_for(config.id), updated)
                self.assertIs(service.agent_for(config.id, config), config)
                self.assertIs(service.agent_for(config.id), updated)
        self.assertEqual(llm.call_count, 3)

    def test_create_llm_uses_connection_and_thinking_settings(self):
        config = ModelConfig.model_validate(CUSTOM)
        with patch("app.agent.llm.ResearchDeepSeek") as factory:
            clients = create_llm(replace(Settings.load(), deepseek_key=""), model=config)
        self.assertIs(clients, factory.return_value)
        kwargs = factory.call_args.kwargs
        try:
            self.assertEqual((kwargs["model"], kwargs["base_url"], kwargs["api_key"]),
                             (CUSTOM["model"], CUSTOM["base_url"], KEY))
            self.assertEqual(kwargs["extra_body"], {"thinking": {"type": "disabled"}})
            self.assertEqual(kwargs["max_tokens"], config.max_output)
            self.assertFalse(kwargs["http_client"].follow_redirects)
        finally:
            kwargs["http_client"].close()

    def test_model_http_request_pins_public_dns_and_preserves_tls_name(self):
        request = httpx.Request("POST", "https://example.com/v1/chat/completions")
        with patch("app.agent.llm.resolve_public_address", return_value="93.184.215.14"):
            pin_model_request(request)
        self.assertEqual(request.url.host, "93.184.215.14")
        self.assertEqual(request.headers["host"], "example.com")
        self.assertEqual(request.extensions["sni_hostname"], "example.com")


class ModelReplyTests(IsolatedAsyncioTestCase):
    async def test_chat_reply_uses_same_custom_connection_without_workspace_key(self):
        config = ModelConfig.model_validate(CUSTOM)
        settings = replace(Settings.load(), deepseek_key="")
        response = AIMessage(content="我已整理完。可以查看全文。")
        with patch("app.services.reports.create_llm") as factory:
            factory.return_value.ainvoke = AsyncMock(return_value=response)
            reply = await build_chat_reply(ResearchTask("task", "session"), "报告", [], settings, model=config)
        self.assertEqual(reply, response.text)
        factory.assert_called_once_with(settings, thinking=False, model=config)
