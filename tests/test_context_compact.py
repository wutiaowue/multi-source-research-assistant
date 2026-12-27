import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch

from httpx import Request, Response
from langchain_core.messages import AIMessage, AIMessageChunk
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from openai import BadRequestError

from app.config import Settings
from app.context_budget import RETAIN_RATIO, estimate_tokens, resolve_threshold, retain_budget, session_tokens
from app.history import TaskHistory
from app.models import BUILTIN
from app.services.context_compact import is_context_overflow, maybe_compact
from app.services.research_runner import execute, research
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
    def test_estimates_tokens_and_tail_budget(self):
        self.assertEqual([estimate_tokens(text) for text in ("中文" * 200, "a" * 40, "", "你abcde")],
                         [404, 14, 4, 7])
        self.assertEqual(RETAIN_RATIO, 0.16)
        self.assertEqual([retain_budget(CONFIG.model_copy(update={"context_window": size}))
                          for size in (128_000, 256_000)], [20_480, 40_960])

    def test_context_overflow_matching(self):
        wrapped = ValueError("model failed")
        wrapped.__cause__ = RuntimeError("upstream failed")
        wrapped.__cause__.body = {"error": {"message": "maximum context length exceeded"}}
        wrapped.__cause__.status_code = 400
        limited = ValueError("too many tokens")
        limited.status_code = 429
        for error, expected in ((wrapped, True), (ValueError("prompt is too long"), True),
                                (ValueError("超过可用上下文"), True), (limited, False),
                                (ValueError("failed to connect"), False)):
            with self.subTest(error=error):
                self.assertEqual(is_context_overflow(error), expected)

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

    async def test_at_threshold_with_no_room_for_tail_persists_summary_and_counts_current_usage(self):
        service, task, session, old = self.fixture(600)
        result = AIMessage(content="销量为 30。[[E1]] 证据不足。",
                           usage_metadata={"input_tokens": 45, "output_tokens": 12, "total_tokens": 57})
        llm = SimpleNamespace(ainvoke=AsyncMock(return_value=result))
        with (
            patch("app.services.context_compact.create_llm", return_value=llm) as model,
            patch("app.services.context_compact.asyncio.timeout", wraps=asyncio.timeout) as timeout,
            patch("app.services.context_compact.retain_budget", return_value=1),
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
        self.assertEqual(task.events[-1]["tail_turns"], 0)
        self.assertEqual(task.events[-1]["baseline_tokens"], task.events[-1]["summary_tokens"] + 48)
        self.assertNotIn("usage", task.snapshot())
        self.assertEqual(service.history.save.call_args.kwargs["context"]["compact_summary"], result.text)
        self.assertEqual(session_tokens([old, task.turn()]), 57)
        task.add_usage({"input_tokens": 10, "output_tokens": 2})
        self.assertEqual(task.snapshot()["usage"], {"input_tokens": 55, "output_tokens": 14})

    async def test_all_turns_fit_in_tail_without_reset(self):
        service, task, session, _ = self.fixture(600)
        with patch("app.services.context_compact.summarize", new_callable=AsyncMock) as summarize:
            self.assertFalse(await maybe_compact(service, task, session, CONFIG))
        summarize.assert_not_awaited()
        service.history.save.assert_not_called()
        service.checkpointer.adelete_thread.assert_not_awaited()
        self.assertEqual([event["kind"] for event in task.events], ["running"])

    async def test_keeps_six_recent_turns_and_summarizes_old_tail_on_next_reset(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        store = TaskHistory(folder / "history.sqlite3")
        store.start()
        checkpointer = SimpleNamespace(adelete_thread=AsyncMock())
        service = SimpleNamespace(history=store, checkpointer=checkpointer, settings=object())
        config = CONFIG.model_copy(update={"context_window": 128_000})
        for index in range(8):
            turn = saved_turn(f"old-{index}", 100, 0)
            turn["question"] = f"问题 {index}"
            turn["task"]["markdown"] = "报告" * (1150 if index == 7 else 400)
            store.save(turn)
        task = ResearchTask("reset", "session", state="running")
        session = Session("session", checkpoint_id="prior")
        async def reply(service, current, cfg, turns, previous):
            current.add_usage({"input_tokens": 15, "output_tokens": 4}, summary=True)
            return "已有摘要"

        summarize = AsyncMock(side_effect=reply)
        with patch("app.services.context_compact.summarize", summarize) as summary:
            self.assertTrue(await maybe_compact(service, task, session, config))
            self.assertEqual([item[0] for item in summary.await_args.args[3]], ["问题 0", "问题 1"])
            self.assertEqual(session.compact_tail, [f"old-{index}" for index in range(2, 8)])
            self.assertEqual(len(session.legacy_messages), 14)
            self.assertEqual(len(session.legacy_messages[-1]["content"]), 2000)
            event = task.events[-1]
            self.assertEqual(event["tail_turns"], 6)
            self.assertEqual(event["baseline_tokens"], event["summary_tokens"] + event["tail_tokens"] + 48 + 4 * 6)
            self.assertEqual(store.get("reset")["usage"], {"input_tokens": 15, "output_tokens": 4})
            self.assertNotIn("usage", store.conversations(session_id="session")[0]["turns"][-1]["task"])
            self.assertEqual(restore_session(store, folder, "session").legacy_messages, session.legacy_messages)

            reset = saved_turn("reset", 600, 0, compact=True)
            reset["question"] = "压缩后的问题"
            store.save(reset)
            restored = restore_session(store, folder, "session")
            self.assertEqual([message["content"] for message in restored.legacy_messages[2::2]],
                             [f"问题 {index}" for index in range(3, 8)] + ["压缩后的问题"])
            retry = ResearchTask("next", "session", state="running")
            self.assertTrue(await maybe_compact(service, retry, restored, config))
            self.assertEqual([item[0] for item in summary.await_args.args[3]],
                             [f"问题 {index}" for index in range(2, 8)])
            self.assertEqual(restored.compact_tail, ["reset"])

    async def test_model_exception_or_new_number_falls_back_and_keeps_citation(self):
        for payload in (TimeoutError(), AIMessage(content="销量为 31。[[E1]] 证据不足。"),
                        AIMessage(content="长" * 401), AIMessage(content="销量为 30。[[E2]] 证据不足。")):
            with self.subTest(payload=type(payload).__name__):
                service, task, session, _ = self.fixture(600)
                mock_args = {"side_effect" if isinstance(payload, Exception) else "return_value": payload}
                call = AsyncMock(**mock_args)
                with (patch("app.services.context_compact.create_llm", return_value=SimpleNamespace(ainvoke=call)),
                      patch("app.services.context_compact.retain_budget", return_value=1)):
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

        with (patch("app.services.context_compact.create_llm", return_value=SimpleNamespace(ainvoke=unavailable)),
              patch("app.services.context_compact.retain_budget", return_value=1)):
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
        initial["question"] += "前情" * 100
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


class OverflowTests(IsolatedAsyncioTestCase):
    def fixture(self, *, precompact=False, fail_twice=False):
        task = ResearchTask("b", "session", question="继续查证", model_config=CONFIG)
        session = Session("session", checkpoint_id="prior")
        history = Mock()
        old = saved_turn("a", 600 if precompact else 20, 0)
        old["question"] += "前情" * 100
        history.conversations.side_effect = lambda **_: [{"turns": [old, task.turn()]}]
        history.get_turn.return_value = old
        attempts = []

        async def stream(payload, *, config, **kwargs):
            attempts.append((payload["messages"], config["configurable"].copy(), task.draft))
            if len(attempts) == 1 or fail_twice:
                chunk = AIMessageChunk(content="旧草稿", id="draft")
                yield {"type": "messages", "ns": (), "data": (chunk, {"langgraph_node": "model"})}
                response = Response(400, request=Request("POST", "https://model.example/chat/completions"))
                raise BadRequestError("invalid request", response=response,
                                      body={"error": {"message": "maximum context length exceeded"}})
            yield {"type": "values", "ns": (), "data": {"messages": [AIMessage(content="重试结果")]}}

        service = SimpleNamespace(history=history, settings=Settings.load(),
                                  checkpointer=SimpleNamespace(adelete_thread=AsyncMock()),
                                  agent_for=Mock(return_value=SimpleNamespace(astream=stream)))
        return service, task, session, attempts

    async def test_retries_same_question_with_summary_only_and_no_checkpoint(self):
        service, task, session, attempts = self.fixture()
        with patch("app.services.context_compact.create_llm", side_effect=ValueError):
            self.assertEqual(await research(service, task, session), "重试结果")
        (first, config, _), (retried, retry_config, draft) = attempts
        self.assertEqual(config["checkpoint_id"], "prior")
        self.assertNotIn("checkpoint_id", retry_config)
        self.assertEqual(retried, [*session.legacy_messages, first[-1]])
        self.assertEqual(len(session.legacy_messages), 2)
        self.assertEqual(session.compact_tail, [])
        self.assertEqual(draft, "")
        self.assertIn("上下文超出模型上限", task.events[-1]["message"])
        self.assertGreater(task.events[-1]["baseline_tokens"], 0)
        service.checkpointer.adelete_thread.assert_awaited_once_with("session")

    async def test_second_overflow_fails_even_if_already_compacted_at_threshold(self):
        service, task, session, attempts = self.fixture(precompact=True, fail_twice=True)
        with patch("app.services.context_compact.create_llm", side_effect=ValueError):
            await execute(service, task, session)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(sum("baseline_tokens" in event for event in task.events), 2)
        self.assertEqual(task.state, "failed")
        self.assertEqual(task.events[-1]["message"], "上下文仍超出模型上限，请新建会话或缩短输入")
        self.assertEqual(task.draft, "")


class EndOfTurnCompactionTests(MessageFixture):
    def test_crossing_threshold_compacts_before_completion_without_a_follow_up(self):
        self.client.post("/api/models", json={"id": BUILTIN.id, "label": BUILTIN.label, "model": BUILTIN.model,
                                            "context_window": 4096, "max_output": 512, "compact_threshold": 600}
                         ).raise_for_status()

        async def reply(task, *_):
            task.add_usage({"input_tokens": 590, "output_tokens": 10})
            return "我把研报整理好了。"

        cleanup_started, release_cleanup = Event(), Event()
        delete_thread = AsyncSqliteSaver.adelete_thread

        async def delayed_delete(checkpointer, thread_id):
            if any((self.folder / thread_id).glob("*/report.md")):
                cleanup_started.set()
                await asyncio.to_thread(release_cleanup.wait, 6)
            await delete_thread(checkpointer, thread_id)

        with (
            patch("app.services.reports.build_chat_reply", side_effect=reply),
            patch.object(AsyncSqliteSaver, "adelete_thread", delayed_delete),
        ):
            task = self.submit("本轮跨过阈值的问题")
            try:
                self.assertTrue(cleanup_started.wait(6))
                self.assertEqual(self.client.get(f"/api/tasks/{task['id']}").json()["state"], "running")
            finally:
                release_cleanup.set()
            finished = self.complete(task)

        events = finished["events"]
        reset = next(event for event in events if event.get("baseline_tokens") is not None)
        self.assertTrue(reset["after_turn"])
        self.assertEqual(reset["tail_turns"], 1)
        self.assertEqual(events[-1]["kind"], "completed")
        self.assertEqual(finished["usage"], {"input_tokens": 590, "output_tokens": 10})
        store = TaskHistory(self.folder / "history.sqlite3")
        turns = store.conversations(session_id=finished["session_id"])[0]["turns"]
        self.assertEqual(session_tokens(turns), 0)
        restored = restore_session(store, self.folder, finished["session_id"])
        self.assertIsNone(restored.checkpoint_id)
        self.assertEqual(restored.compact_tail, [finished["id"]])
        self.assertEqual([message["role"] for message in restored.legacy_messages], ["user", "assistant"])
        self.assertEqual(restored.legacy_messages[0]["content"], "本轮跨过阈值的问题")
        self.assertEqual(restored.legacy_messages[1]["content"], finished["markdown"])

        follow_up = self.complete(self.submit("接着查证", finished["session_id"]))
        self.assertFalse(any(event["kind"] == "compact" for event in follow_up["events"]))
        self.assertIn("本轮跨过阈值的问题", self.observed["接着查证"][0])
