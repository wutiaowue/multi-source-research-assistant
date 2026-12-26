from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.main_agent import build_agent
from app.config import Settings
from app.context_budget import session_tokens
from app.models import BUILTIN
from app.services.context import task_context
from app.services.live_compact import LiveCompactionMiddleware
from app.services.state import ResearchTask, Session


class LiveCompactionTests(IsolatedAsyncioTestCase):
    async def test_crossing_threshold_compacts_before_pending_tool_and_next_model(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        attachment = folder / "事实.txt"
        attachment.write_text("继续核对的证据", encoding="utf-8")
        session = Session("live", files={attachment.name: attachment})
        cfg = BUILTIN.model_copy(update={"context_window": 4096, "compact_threshold": 600, "max_output": 500})
        task = ResearchTask("live-task", session.id, state="running", question="核对附件", model_config=cfg)
        model_inputs = []
        test = self

        class Model(FakeMessagesListChatModel):
            def bind_tools(self, tools, **kwargs):
                return self.bind(**kwargs)

            async def _agenerate(self, messages, **kwargs):
                model_inputs.append(messages)
                if len(model_inputs) == 2:
                    test.assertEqual(task.state, "running")
                    test.assertTrue(any(event.get("usage_before_reset") == 600 for event in task.events))
                    test.assertIsInstance(messages[-1], ToolMessage)
                    test.assertEqual(messages[-1].tool_call_id, "read")
                    test.assertIn("继续核对的证据", messages[-1].text)
                return self._generate(messages, **kwargs)

        model = Model(responses=[
            AIMessage(content="", tool_calls=[{
                "name": "read_uploaded_file", "id": "read", "args": {"filename": attachment.name},
            }], usage_metadata={"input_tokens": 590, "output_tokens": 10, "total_tokens": 600}),
            AIMessage(content="# 研报\n\n已核对附件。",
                      usage_metadata={"input_tokens": 45, "output_tokens": 10, "total_tokens": 55}),
        ])
        settings = Settings("", "", "", "", "", "", "localhost", 3307, "", "", "sales")
        agent = build_agent(settings, InMemorySaver(), model=model)
        config = {"configurable": {"thread_id": session.id}}
        summary = AsyncMock(return_value="此前已经确定统计口径。")
        with patch("app.services.live_compact.summarize", summary), task_context(task, session):
            await agent.ainvoke({"messages": [
                ("user", "旧问题" * 280), ("assistant", "旧详情" * 280), ("user", task.question),
            ]}, config=config)

        self.assertEqual(len(model_inputs), 2)
        self.assertIn("旧详情", "\n".join(message.text for message in model_inputs[0]))
        compacted = "\n".join(message.text for message in model_inputs[1])
        self.assertIn("此前已经确定统计口径", compacted)
        self.assertIn("核对附件", compacted)
        self.assertNotIn("旧详情", compacted)
        summary.assert_awaited_once()
        self.assertEqual(task.total_usage, 655)
        self.assertEqual(session_tokens([task.turn()]), 55)

    async def test_specialist_compacts_in_place_and_main_agent_rebases_before_resuming(self):
        settings = Settings("", "", "", "", "", "", "localhost", 3307, "", "", "sales")
        expert = LiveCompactionMiddleware(settings, root=False)
        main = LiveCompactionMiddleware(settings, root=True)
        cfg = BUILTIN.model_copy(update={"context_window": 4096, "compact_threshold": 600, "max_output": 500})
        task = ResearchTask("expert-task", "session", state="running", model_config=cfg, history_context_tokens=200)
        pending = AIMessage(id="expert-result", content="", tool_calls=[{"name": "lookup", "id": "next", "args": {}}],
                            usage_metadata={"input_tokens": 390, "output_tokens": 10, "total_tokens": 400})
        specialist_messages = [HumanMessage(content="委派问题"),
                               AIMessage(content="老材料" * 400), AIMessage(content="最近发现"), pending]
        main_result = ToolMessage(content="专家刚返回的证据", tool_call_id="expert")
        main_messages = [HumanMessage(content="历史旧问题" * 400), HumanMessage(content="当前问题"),
                         AIMessage(content="", tool_calls=[{"name": "task", "id": "expert", "args": {}}]), main_result]
        with patch("app.services.live_compact.summarize", AsyncMock(return_value="保留前情")):
            with task_context(task, Session(task.session_id)):
                update = await expert.aafter_model({"messages": specialist_messages}, None)
                self.assertIs(update["messages"][-1], pending)
                self.assertTrue(task.root_compaction_pending)
                self.assertEqual(task.events[-1]["usage_before_reset"], 400)
                update = await main.abefore_model({"messages": main_messages}, None)

        self.assertIs(update["messages"][-1], main_result)
        self.assertFalse(task.root_compaction_pending)
        self.assertEqual(task.total_usage, 400)
