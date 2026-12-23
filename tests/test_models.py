import json
import os
import socket
from dataclasses import replace
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase, skipIf
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.agent.llm import create_llm, pin_model_request
from app.config import Settings
from app.models import BUILTIN_MODEL, ModelConfig, ModelRegistry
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


class ModelTransportTests(TestCase):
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
