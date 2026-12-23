from dataclasses import replace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from langchain_core.messages import AIMessage

from app.config import Settings
from app.services.reports import (
    CHAT_PROMPT,
    CONFLICT,
    GAP,
    INVALID_CHAT,
    STYLE_FALLBACKS,
    STYLE_PROMPTS,
    build_chat_reply,
)
from app.services.state import ResearchTask
from tests.message_fixture import MessageFixture

STYLES = ("warm", "concise", "professional", "friendly", "calm")


class ChatReplyTests(IsolatedAsyncioTestCase):
    async def test_all_fallback_styles_follow_fact_and_length_rules(self):
        for style in STYLES:
            for gap in (False, True):
                for conflict in (False, True):
                    with self.subTest(style=style, gap=gap, conflict=conflict):
                        source = "# 研报\n\n结论。"
                        if gap:
                            source += "证据不足。"
                        if conflict:
                            source += "统计口径不一致。"
                        task = ResearchTask("task", "session", reply_style=style)
                        reply = await build_chat_reply(task, source, [], None, style)
                        sentences = reply.removesuffix("。").split("。")
                        self.assertIn(len(sentences), (2, 3))
                        self.assertTrue(all(0 < len(sentence) < 24 for sentence in sentences))
                        self.assertIn("我", sentences[0])
                        self.assertEqual(bool(GAP.search(reply)), gap)
                        self.assertEqual(bool(CONFLICT.search(reply)), conflict)
                        self.assertFalse(any(char.isnumeric() for char in reply))
                        self.assertIsNone(INVALID_CHAT.search(reply))

    async def test_each_model_call_uses_the_shared_rules_and_its_own_style(self):
        self.assertEqual(set(STYLE_PROMPTS), set(STYLES))
        self.assertEqual(set(STYLE_FALLBACKS), set(STYLES))
        self.assertEqual(len(set(STYLE_PROMPTS.values())), len(STYLES))
        settings = replace(Settings.load(), deepseek_key="fixture")
        task = ResearchTask("task", "session")
        model = AsyncMock()
        model.ainvoke.return_value = AIMessage(content="我已整理好。可以查看全文。")
        with patch("app.services.reports.create_llm", return_value=model):
            for style in STYLES:
                await build_chat_reply(task, "报告正文", ["证据摘录"], settings, style)
        prompts = [call.args[0][0] for call in model.ainvoke.await_args_list]
        self.assertEqual(prompts, [("system", STYLE_PROMPTS[style]) for style in STYLES])
        self.assertTrue(all(prompt.startswith(CHAT_PROMPT) for _, prompt in prompts))
        self.assertTrue(all(call.kwargs == {"max_tokens": 140} for call in model.ainvoke.await_args_list))


class ChatReplySubmissionTests(MessageFixture):
    def test_unknown_style_is_rejected_before_a_task_is_created(self):
        for invalid in ("evil", "bogus", "Warm", " warm "):
            with self.subTest(invalid=invalid):
                response = self.client.post("/api/tasks", data={"question": "验收", "reply_style": invalid})
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["detail"], "不支持的回复风格")
        self.assertEqual(self.history(), [])
        self.assertEqual(self.observed, {})

    def test_omitted_and_empty_styles_default_to_warm(self):
        for fields in ({}, {"reply_style": ""}):
            with self.subTest(fields=fields):
                task = self.complete(self.submit("验收", **fields))
                self.assertEqual(task["reply_style"], "warm")
                self.assertTrue(task["chat_reply"].startswith("我把研报整理好了。"))
                persisted = self.client.get(f"/api/tasks/{task['id']}").json()
                self.assertEqual(persisted["reply_style"], "warm")

    def test_edit_and_follow_up_store_the_submitted_style_and_preserve_earlier_turn(self):
        first = self.complete(self.submit("首问", reply_style="friendly"))
        followup = self.submit("进行中", first["session_id"], "附件", reply_style="calm")
        self.assertTrue(self.started.wait(6))
        edited = self.complete(self.submit("编辑后", first["session_id"], edit_task_id=followup["id"],
                                           reply_style="professional"))
        saved, replacement = self.client.get("/api/history?include_markdown=1").json()["conversations"][0]["turns"]
        self.assertEqual(saved["task"], first)
        self.assertEqual(replacement["task"], edited)
        self.assertEqual(edited["reply_style"], "professional")
        self.assertNotEqual(first["chat_reply"], edited["chat_reply"])
        self.assertEqual(first["markdown"], edited["markdown"])
