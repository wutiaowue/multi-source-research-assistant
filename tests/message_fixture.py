import asyncio
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase

from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.agent.main_agent import build_agent
from app.config import Settings
from app.evidence import current_evidence
from app.main import create_app
from app.services.context import attachments, current_task
from tests.e2e_fixtures import AUTH_HEADERS, TEST_TOKEN, call


class MessageFixture(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        started = self.started = Event()
        stopped = self.stopped = Event()
        observed = self.observed = {}

        class Model(FakeMessagesListChatModel):
            def bind_tools(self, tools, **kwargs):
                return self.bind(**kwargs)

            async def _agenerate(self, messages, **kwargs):
                question = current_task.get().question
                observed[question] = (
                    [m.text for m in messages], dict(attachments.get()), dict(current_evidence.get().materials),
                )
                if question == "进行中":
                    if not isinstance(messages[-1], ToolMessage):
                        read = call("read_uploaded_file", "read", filename="记录.txt")
                        return ChatResult(generations=[ChatGeneration(message=read)])
                    started.set()
                    try:
                        await asyncio.sleep(20)
                    finally:
                        stopped.set()
                return ChatResult(generations=[ChatGeneration(message=AIMessage(content="# 结果\n\n已完成"))])

        def factory(settings, checkpointer):
            return build_agent(settings, checkpointer, model=Model(responses=[]))

        self.factory = factory
        self.client = self.enterContext(self.browser())

    def browser(self):
        settings = replace(Settings.load(), app_token=TEST_TOKEN, allowed_hosts=("testserver",))
        app = create_app(data_dir=self.folder, agent_factory=self.factory, settings=settings)
        return TestClient(app, headers=AUTH_HEADERS)

    def submit(self, question, session_id=None, attachment=None, **fields):
        if session_id:
            fields["session_id"] = session_id
        files = {"files": ("记录.txt", attachment.encode())} if attachment else None
        response = self.client.post("/api/tasks", data={"question": question, **fields}, files=files)
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()

    def complete(self, task):
        with self.client.websocket_connect(f"/ws/{task['id']}") as ws:
            while task["state"] in {"queued", "running"}:
                task = ws.receive_json()
        self.assertEqual(task["state"], "completed", task)
        return task

    def pending(self, session_id=None):
        task = self.submit("进行中", session_id, "新附件正文")
        self.assertTrue(self.started.wait(6))
        return task

    def history(self):
        return self.client.get("/api/history").json()["conversations"]
