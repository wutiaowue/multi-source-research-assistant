import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch

from langchain_core.messages import AIMessage

from app.context_budget import resolve_threshold, session_tokens
from app.history import TaskHistory
from app.models import BUILTIN
from app.services.context_compact import maybe_compact
from app.services.session_state import restore_session
from app.services.state import ResearchTask, Session
from tests.message_fixture import MessageFixture

CONFIG = BUILTIN.model_copy(update={"context_window": 1024, "max_output": 512, "compact_threshold": 600})


def saved_turn(task_id, input_tokens, output_tokens, compact=False):
    return {"question": "此前调查的问题", "attachments": [], "task": {
        "id": task_id, "state": "completed", "session_id": "session",
        "events": [{"kind": "compact"}] if compact else [],
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
        "markdown": "# 结果\n\n销量为 30。[[E1]]\n\n证据不足，范围待核实。",
    }}


class CumulativeUsageTests(TestCase):
    def test_sum_and_reset_at_marked_turn(self):
        first, second, third = saved_turn("a", 50, 10), saved_turn("b", 80, 20), saved_turn("c", 2, 8)
        self.assertEqual(session_tokens([]), 0)
        unmeasured = {"task": {"events": [], "usage": {"input_tokens": None}}}
        self.assertEqual(session_tokens([first, second, unmeasured]), 160)
        second["task"]["events"] = [{"kind": "compact"}]
        self.assertEqual(session_tokens([first, second, third]), 110)
        self.assertEqual(resolve_threshold(CONFIG), 600)
        self.assertEqual(resolve_threshold(CONFIG.model_copy(update={"compact_threshold": 0})), 819)


class CompactTests(IsolatedAsyncioTestCase):
    def fixture(self, used):
        task, session = ResearchTask("b", "session", state="running"), Session("session", checkpoint_id="prior")
        task.publish("running", "开始分析研究问题")
        old = saved_turn("a", used, 0)
        history = Mock()
        history.conversations.return_value = [{"turns": [old, task.turn()]}]
        history.get_turn.return_value = old
        service = SimpleNamespace(history=history, settings=object(),
                                  checkpointer=SimpleNamespace(adelete_thread=AsyncMock()))
        return service, task, session, old

    async def test_below_threshold_never_loads_reports_or_deletes_checkpoint(self):
        service, task, session, _ = self.fixture(599)
        with patch("app.services.context_compact.create_llm") as model:
            self.assertFalse(await maybe_compact(service, task, session, CONFIG))
        model.assert_not_called()
        service.history.get_turn.assert_not_called()
        service.checkpointer.adelete_thread.assert_not_awaited()
        self.assertEqual([event["kind"] for event in task.events], ["running"])

    async def test_at_threshold_resets_thread_persists_summary_and_counts_current_usage(self):
        service, task, session, old = self.fixture(600)
        result = AIMessage(content="销量为 30。[[E1]] 证据不足。",
                           usage_metadata={"input_tokens": 45, "output_tokens": 12, "total_tokens": 57})
        llm = SimpleNamespace(ainvoke=AsyncMock(return_value=result))
        with (
            patch("app.services.context_compact.create_llm", return_value=llm) as model,
            patch("app.services.context_compact.asyncio.timeout", wraps=asyncio.timeout) as timeout,
        ):
            self.assertTrue(await maybe_compact(service, task, session, CONFIG))
            self.assertFalse(await maybe_compact(service, task, session, CONFIG))
        model.assert_called_once_with(service.settings, thinking=False, model=CONFIG)
        timeout.assert_called_once_with(9)
        self.assertEqual(llm.ainvoke.await_args.kwargs["max_tokens"], 320)
        self.assertIn("[[E1]]", llm.ainvoke.await_args.args[0][1][1])
        service.checkpointer.adelete_thread.assert_awaited_once_with("session")
        self.assertIsNone(session.checkpoint_id)
        self.assertEqual([message["role"] for message in session.legacy_messages], ["user", "assistant"])
        self.assertTrue(session.legacy_messages[0]["content"].startswith("【此前会话已压缩，摘要如下】"))
        self.assertEqual(session.legacy_messages[1]["content"], "已了解前情，继续回答。")
        self.assertEqual([event["kind"] for event in task.events], ["running", "compact", "compact"])
        self.assertIn("历史报告仍可查看", task.events[-1]["message"])
        self.assertEqual(service.history.save.call_args.kwargs["context"]["compact_summary"], result.text)
        self.assertEqual(session_tokens([old, task.turn()]), 57)

    async def test_model_exception_or_new_number_falls_back_and_keeps_citation(self):
        for payload in (TimeoutError(), AIMessage(content="销量为 31。[[E1]] 证据不足。"),
                        AIMessage(content="长" * 401), AIMessage(content="销量为 30。[[E2]] 证据不足。")):
            with self.subTest(payload=type(payload).__name__):
                service, task, session, _ = self.fixture(600)
                mock_args = {"side_effect" if isinstance(payload, Exception) else "return_value": payload}
                call = AsyncMock(**mock_args)
                with patch("app.services.context_compact.create_llm", return_value=SimpleNamespace(ainvoke=call)):
                    self.assertTrue(await maybe_compact(service, task, session, CONFIG))
                self.assertIn("问题：此前调查的问题 结论：销量为 30。[[E1]]", session.compact_summary)
                self.assertNotIn("31", session.compact_summary)
                self.assertLessEqual(len(session.compact_summary), 400)
                self.assertEqual(task.state, "running")

    async def test_cancel_during_summary_does_not_record_a_reset(self):
        service, task, session, _ = self.fixture(600)
        started = asyncio.Event()

        async def unavailable(*args, **kwargs):
            started.set()
            await asyncio.Event().wait()

        with patch("app.services.context_compact.create_llm", return_value=SimpleNamespace(ainvoke=unavailable)):
            worker = asyncio.create_task(maybe_compact(service, task, session, CONFIG))
            await asyncio.wait_for(started.wait(), timeout=1)
            worker.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await worker
        self.assertEqual([event["kind"] for event in task.events], ["running"])
        self.assertEqual(session.checkpoint_id, "prior")
        service.checkpointer.adelete_thread.assert_not_awaited()


class CompactHistoryTests(MessageFixture):
    def setUp(self):
        super().setUp()
        self.store = TaskHistory(self.folder / "history.sqlite3")
        self.client.post("/api/models", json={"id": BUILTIN.id, "label": BUILTIN.label, "model": BUILTIN.model,
                                            "context_window": 1024, "max_output": 512, "compact_threshold": 600}
                         ).raise_for_status()
        self.first = self.complete(self.submit("较早的问题"))
        initial = self.store.get_turn(self.first["id"])
        initial["task"]["usage"] = {"input_tokens": 500, "output_tokens": 100}
        self.store.save(initial)
        self.session = self.first["session_id"]

    def test_recall_after_compaction_restores_pre_turn_baseline(self):
        with patch("app.services.context_compact.create_llm", side_effect=ValueError):
            pending = self.pending(self.session)
            self.assertIn("此前会话已压缩", "".join(self.observed["进行中"][0]))
            self.assertEqual(self.client.post(f"/api/tasks/{pending['id']}/recall").status_code, 200)
            self.assertEqual(self.store.restore_context(self.session)["compact_summary"], "")
            self.assertEqual(session_tokens(self.history()[0]["turns"]), 600)
            resent = self.complete(self.submit("重新提问", self.session))
        self.assertEqual(sum(event["kind"] == "compact" for event in resent["events"]), 2)
        self.assertEqual(self.store.get(self.first["id"])["markdown"], self.first["markdown"])

    def test_active_edit_retains_reset_and_saved_summary_survives_restore(self):
        with patch("app.services.context_compact.create_llm", side_effect=ValueError) as llm:
            pending = self.pending(self.session)
            edited = self.complete(self.submit("修改后的问题", self.session, edit_task_id=pending["id"]))
        self.assertEqual(llm.call_count, 1)
        self.assertEqual(sum(event["kind"] == "compact" for event in edited["events"]), 2)
        restored = restore_session(self.store, self.folder, self.session)
        self.assertIn("较早的问题", restored.compact_summary)
        self.assertEqual(restored.compacted_at, edited["id"])
        self.assertEqual(session_tokens(self.history()[0]["turns"]), 0)
