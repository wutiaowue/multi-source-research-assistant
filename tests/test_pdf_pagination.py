import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from pypdf import PdfReader

from app.documents.reports import format_report_markdown, write_report_pdf


class PdfPaginationTests(TestCase):
    def test_report_fields_match_the_frontend_markdown_fixture(self):
        fixture = Path(__file__).parent / "fixtures" / "report_fields.json"
        sample = json.loads(fixture.read_text(encoding="utf-8"))
        self.assertEqual(format_report_markdown(sample["input"]), sample["normalized"])

    def export(self, rows: str, *, filler: int) -> PdfReader:
        url = "https://example.org/evidence"
        with TemporaryDirectory() as directory:
            markdown = Path(directory) / "report.md"
            pdf = markdown.with_suffix(".pdf")
            markdown.write_text(
                "# 分页测试\n\n" + "填充段落。\n\n" * filler
                + "| 主体 | 6 月数据 | 同比 | 口径 |\n| --- | --- | --- | --- |\n"
                + rows.replace("EVIDENCE_URL", url),
                encoding="utf-8",
            )
            write_report_pdf(markdown, pdf, {url})
            return PdfReader(pdf)

    def test_normal_row_moves_to_next_page_together(self):
        row = "ROWSTART " + "数据校验" * 21 + " ROWEND"
        report = self.export(
            f"| 比亚迪 | {row} | +5.5% | [证据 1 · 原网页](EVIDENCE_URL) |\n"
            "| 次行 | NEXTROW | — | 统计口径 |",
            filler=22,
        )
        self.assertEqual(len(report.pages), 2)
        self.assertNotIn("主体", report.pages[0].extract_text())
        page = report.pages[1]
        text = page.extract_text()
        for part in ("主体", "比亚迪", "ROWSTART", "ROWEND", "NEXTROW"):
            self.assertIn(part, text)
        self.assertIn("https://example.org/evidence", [
            link.get_object()["/A"]["/URI"] for link in page["/Annots"]
        ])

    def test_row_taller_than_page_still_exports(self):
        row = "ROWSTART " + "数据校验" * 170 + " ROWEND"
        report = self.export(
            f"| 长行 | {row} | — | 统计口径 |\n| 次行 | NEXTROW | — | 统计口径 |",
            filler=18,
        )
        pages = [page.extract_text() for page in report.pages]
        self.assertGreater(len(pages), 1)
        self.assertNotIn("ROWSTART", pages[0])
        self.assertIn("ROWSTART", pages[1])
        self.assertIn("ROWEND", pages[-1])
        self.assertIn("NEXTROW", pages[-1])
        self.assertTrue(all("主体" in page for page in pages[1:]))

    def test_multi_page_table_repeats_header_at_row_boundaries(self):
        rows = "\n".join(
            f"| START{i:02} | {'数据校验' * 21} END{i:02} | — | 统计口径 |"
            for i in range(20)
        )
        pages = [page.extract_text() for page in self.export(rows, filler=0).pages]
        self.assertGreater(len(pages), 1)
        self.assertTrue(all("主体" in page for page in pages))
        for i in range(20):
            containing = [page for page in pages if f"START{i:02}" in page]
            self.assertEqual(len(containing), 1)
            self.assertIn(f"END{i:02}", containing[0])
