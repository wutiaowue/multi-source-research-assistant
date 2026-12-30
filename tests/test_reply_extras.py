import json
from dataclasses import replace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from langchain_core.messages import AIMessage

from app.config import Settings
from app.services.reply_extras import FALLBACK_FOLLOW_UPS, build_reply_extras, validate_extras
from app.services.state import ResearchTask

BODY = """# 销量核验

## 核验结论
- 对照附件确认销量为 **2,200** 辆 [[E1]]。
- 官方原文明确披露统计期限。

## 局限
1. 同期业务数据的统计口径不一致。
2. 去年原始资料仍然存在证据缺口。

## 附录
- 这个章节不应进入回退结果。
"""
FIRST_POINT = "对照附件确认销量为 2200 辆 [[E1]]。"
SECOND_POINT = "官方原文明确披露统计期限。"


class ReplyExtrasValidationTests(TestCase):
    def test_valid_json_deduplicates_and_keeps_verified_citations(self):
        data = {
            "points": [f"- {FIRST_POINT}", FIRST_POINT, SECOND_POINT],
            "caveat": "两份资料的统计口径有差异。",
            "follow_ups": ["“对照官方原文再核实一次？”", "整理核对结果与出处", "整理核对结果与出处"],
        }
        result = validate_extras(f"```json\n{json.dumps(data, ensure_ascii=False)}\n```", BODY)
        self.assertEqual(result.points, [FIRST_POINT, SECOND_POINT])
        self.assertEqual(result.caveat, data["caveat"])
        self.assertEqual(result.follow_ups, ["对照官方原文再核实一次", "整理核对结果与出处"])

    def test_malformed_json_and_non_string_fields_fall_back_by_field(self):
        malformed = "{invalid JSON}"
        invalid_fields = json.dumps({"points": None, "caveat": 1, "follow_ups": [False, 15]})
        for raw in (malformed, invalid_fields):
            with self.subTest(raw=raw):
                result = validate_extras(raw, BODY)
                self.assertEqual(result.points, [
                    "对照附件确认销量为 2,200 辆。", SECOND_POINT, "同期业务数据的统计口径不一致。",
                ])
                self.assertIn("证据缺口", result.caveat)
                self.assertIn("口径存在差异", result.caveat)
                self.assertEqual(result.follow_ups, list(FALLBACK_FOLLOW_UPS))

    def test_filters_forbidden_text_unverified_numbers_and_lengths(self):
        data = {
            "points": ["请耐心等待核验结束。", "官方销量为 9,900 辆。", "字" * 41, None, "短"],
            "caveat": "统计口径仍有 3 项缺口。",
            "follow_ups": [FALLBACK_FOLLOW_UPS[0], "把 9000 辆销量画成图", "暂时无法找到明确出处", "长" * 25],
        }
        result = validate_extras(json.dumps(data, ensure_ascii=False), BODY)
        self.assertIn(SECOND_POINT, result.points)
        self.assertNotIn("9000", result.caveat)
        self.assertIn("口径存在差异", result.caveat)
        self.assertEqual(result.follow_ups, list(FALLBACK_FOLLOW_UPS[:2]))
        self.assertEqual(validate_extras('{"caveat":"' + ("长" * 81) + '"}', "正文已核实。").caveat, "")

    def test_keeps_at_most_four_items_and_omits_optional_fallbacks_without_evidence(self):
        items = ["检查统计范围是否一致", "核对发布机构和生效日期", "列出不同附件的统计周期",
                 "整理正文中披露的口径", "查找报告提到的补充资料"]
        data = {"points": items, "follow_ups": items, "caveat": "请耐心等待更新。"}
        result = validate_extras(json.dumps(data, ensure_ascii=False), "结论已经核实。")
        self.assertEqual(result.points, items[:4])
        self.assertEqual(result.follow_ups, items[:4])
        self.assertEqual(result.caveat, "")
        self.assertEqual(validate_extras("", "简短正文。").points, [])


class ReplyExtrasModelTests(IsolatedAsyncioTestCase):
    async def test_no_settings_no_key_and_model_failure_use_the_same_fallback(self):
        task = ResearchTask("task", "session")
        settings = replace(Settings.load(), deepseek_key="fixture")
        expected = validate_extras("", BODY)
        with patch("app.services.reply_extras.create_llm") as create:
            self.assertEqual(await build_reply_extras(task, BODY, [], None, "warm", None), expected)
            without_key = replace(settings, deepseek_key="")
            self.assertEqual(await build_reply_extras(task, BODY, [], without_key, "warm", None), expected)
            create.assert_not_called()
            create.return_value.ainvoke = AsyncMock(side_effect=TimeoutError)
            self.assertEqual(await build_reply_extras(task, BODY, [], settings, "warm", None), expected)

    async def test_model_call_uses_grounded_prompt_and_counts_usage(self):
        task = ResearchTask("task", "session")
        settings = replace(Settings.load(), deepseek_key="fixture")
        model = AsyncMock()
        model.ainvoke.return_value = AIMessage(
            content=json.dumps({
                "points": [FIRST_POINT, SECOND_POINT], "follow_ups": ["对照官方原文核实销量", "整理核对结果与出处"],
            }),
            usage_metadata={"input_tokens": 20, "output_tokens": 11, "total_tokens": 31},
        )
        with patch("app.services.reply_extras.create_llm", return_value=model) as create:
            result = await build_reply_extras(task, BODY, ["原始证据" * 200] * 7, settings, "concise", None)
        create.assert_called_once_with(settings, thinking=False, model=None)
        call = model.ainvoke.await_args
        self.assertEqual(call.kwargs, {"max_tokens": 420})
        self.assertIn("用最短的直接表述", call.args[0][0][1])
        provided = call.args[0][1][1]
        self.assertIn(BODY, provided)
        self.assertEqual([len(line) for line in provided.split("证据摘录：\n")[1].splitlines()], [400] * 5)
        self.assertEqual(result.points, [FIRST_POINT, SECOND_POINT])
        self.assertEqual(task.usage, {"input_tokens": 20, "output_tokens": 11})

    async def test_snapshot_exposes_reply_extras_only_when_completed(self):
        task = ResearchTask("task", "session", reply_points=[FIRST_POINT], reply_caveat="缺少官方口径。",
                            reply_follow_ups=list(FALLBACK_FOLLOW_UPS))
        for field in ("reply_points", "reply_caveat", "reply_follow_ups"):
            self.assertNotIn(field, task.snapshot())
        task.settle("completed", "已回答")
        saved = task.turn()["task"]
        self.assertEqual(saved["reply_points"], [FIRST_POINT])
        self.assertEqual(saved["reply_caveat"], "缺少官方口径。")
        self.assertEqual(saved["reply_follow_ups"], list(FALLBACK_FOLLOW_UPS))
