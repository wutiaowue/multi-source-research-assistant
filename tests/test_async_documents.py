from pathlib import Path
from tempfile import TemporaryDirectory
from threading import get_ident
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from warnings import catch_warnings, simplefilter

from openpyxl import Workbook
from pandas.errors import Pandas4Warning

from app.config import Settings
from app.documents.attachments import read_workbook
from app.evidence import Evidence
from app.services.context import task_context
from app.services.reports import deliver_report
from app.services.state import ResearchTask, Session
from app.tools.attachments import attachment_tool


class AsyncDocumentTests(IsolatedAsyncioTestCase):
    async def test_workbook_error_uses_the_configured_row_limit(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "data.xlsx"
            workbook = Workbook()
            workbook.active.append(["列名"])
            workbook.active.append([1])
            workbook.active.append([2])
            workbook.save(file)
            workbook.close()
            with patch("app.documents.attachments.WORKBOOK_MAX_ROWS", 1), catch_warnings():
                simplefilter("error", Pandas4Warning)
                with self.assertRaisesRegex(ValueError, "最多支持 1 行"):
                    await read_workbook(file)

    async def test_workbook_parser_runs_off_loop(self):
        loop_thread = get_ident()

        def workbook(*args, **kwargs):
            parse_threads.append(get_ident())
            raise ValueError("invalid workbook")

        parse_threads = []
        tool = attachment_tool(Settings.load())
        session = Session("session", files={"sheet.xlsx": Path("sheet.xlsx")})
        with task_context(ResearchTask("task", session.id), session):
            with patch("app.documents.attachments.pd.ExcelFile", side_effect=workbook), self.assertLogs(
                "app.tools.attachments", level="WARNING",
            ) as logs:
                self.assertIn("附件读取失败", await tool.ainvoke({"filename": "sheet.xlsx"}))
        self.assertEqual(len(logs.output), 1)
        self.assertEqual(len(parse_threads), 1)
        self.assertNotEqual(parse_threads[0], loop_thread)

    async def test_scope_analysis_runs_off_loop(self):
        loop_thread = get_ident()
        parse_threads = []

        def check(markdown, evidence):
            parse_threads.append(get_ident())
            return markdown

        with TemporaryDirectory() as directory:
            with patch("app.services.reports.check_report_scope", side_effect=check):
                with patch("app.services.reports.write_report_pdf"):
                    task = ResearchTask("task", "session")
                    await deliver_report(task, "报告", Evidence(), "", Path(directory))
        self.assertEqual(task.state, "completed")
        self.assertEqual(len(parse_threads), 1)
        self.assertNotEqual(parse_threads[0], loop_thread)
