import json
from pathlib import Path
from unittest import TestCase

from app.data_scope import check_report_scope
from app.evidence import Evidence


class DataScopeTests(TestCase):
    def test_fixed_cases(self):
        path = Path(__file__).with_name("fixtures") / "data_scope.json"
        for case in json.loads(path.read_text(encoding="utf-8")):
            with self.subTest(case=case["name"]):
                evidence = Evidence()
                for number, source in enumerate(case["sources"], 1):
                    evidence.add(f"https://example.org/{number}", "原网页", source)
                fields = ("group", "value", "unit", "period", "basis", "definition", "evidence")
                rows = [dict(zip(fields, row, strict=True)) for row in case["rows"]]
                markdown = f"# 月报\n\n```scope-check\n{json.dumps(rows, ensure_ascii=False)}\n```\n"
                report = check_report_scope(markdown, evidence)
                for text in case["expected"]:
                    self.assertIn(text, report)
                for text in case["absent"]:
                    self.assertNotIn(text, report)
                self.assertNotIn("```scope-check", report)

    def test_missing_or_malformed_data_does_not_pass_check(self):
        for block in ("", "```scope-check\nnot JSON\n```\n", "```scope-check\n[{}]\n```\n"):
            with self.subTest(block=block):
                report = check_report_scope("# 月报\n\n正文\n\n" + block, Evidence())
                self.assertIn("证据不足", report)
                self.assertIn("正文", report)
                self.assertNotIn("```scope-check", report)

    def test_nonlink_source_is_traceable_without_a_fabricated_link(self):
        evidence = Evidence()
        marker = evidence.add_material("业务数据库月度销量", "2026-10，销量 2000 辆，国内零售量")
        row = {"group": "国内销量", "value": "2,000", "unit": "辆", "period": "2026-10",
               "basis": "国内零售量", "definition": "", "evidence": marker[2:-2]}
        markdown = f"# 月报\n\n```scope-check\n{json.dumps([row], ensure_ascii=False)}\n```"
        report, index = evidence.resolve(check_report_scope(markdown, evidence))
        self.assertNotIn("证据不足", report)
        self.assertIn("业务数据库月度销量", report)
        self.assertEqual(index, {})

    def test_accepts_trailing_json_with_scope_fields(self):
        row = dict.fromkeys(("group", "value", "unit", "period", "basis", "definition", "evidence"), "")
        row.update(group="国内销量", value="1200", unit="辆")
        markdown = f"# 月报\n\n```json\n{json.dumps([row], ensure_ascii=False)}\n```"
        report = check_report_scope(markdown, Evidence())
        self.assertNotIn("```json", report)
        self.assertIn("1200 辆", report)
        self.assertIn("证据不足", report)
        self.assertIn("```json", check_report_scope("# 月报\n\n```json\n[1, 2]\n```", Evidence()))
