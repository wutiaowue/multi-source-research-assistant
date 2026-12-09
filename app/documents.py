import csv
import io
import json
import os
import re
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

import pandas as pd
from markdown_it import MarkdownIt
from openpyxl import load_workbook
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from .mineru_cloud import parse_document
from .evidence import cite_attachment

ATTACHMENT_TYPES = {".pdf", ".doc", ".docx", ".xlsx", ".md", ".txt"}
_MARKDOWN = MarkdownIt("commonmark").enable("table")
_REPORT_FIELD = re.compile(r"^ {0,3}\*\*[^*\n]+?(?:\*\*[ \t]*[：:]|[：:]\*\*)")
_FONT = "ResearchReportCJK"


def _register_report_font():
    if _FONT in pdfmetrics.getRegisteredFontNames():
        return
    windows_fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for filename in ("msyh.ttc", "Deng.ttf", "simhei.ttf"):
        font_file = windows_fonts / filename
        if font_file.is_file():
            pdfmetrics.registerFont(TTFont(_FONT, str(font_file)))
            return
    raise RuntimeError("导出 PDF 需要安装微软雅黑、等线或黑体中的一种中文字体。")


_BODY = ParagraphStyle("正文", fontName=_FONT, fontSize=10.5, leading=17, wordWrap="CJK", spaceAfter=8)
_HEADINGS = {
    f"h{level}": ParagraphStyle(
        f"标题{level}", parent=_BODY, fontSize=max(11, 22 - level * 2), spaceBefore=12, leading=24
    )
    for level in range(1, 7)
}


async def read_attachment(path: Path, structured_path: Path, *, filename: str, mineru_token: str) -> str:
    suffix = path.suffix.lower()
    if suffix in {".pdf", ".doc", ".docx"}:
        markdown, structure = await parse_document(path, filename, mineru_token)
        structured_path.write_text(structure, encoding="utf-8")
        return markdown
    if suffix == ".xlsx":
        return read_workbook(path)
    return path.read_text(encoding="utf-8-sig")


def read_workbook(path: Path, *, cite_rows: bool = False) -> str:
    sections = []
    with pd.ExcelFile(path, engine="openpyxl") as workbook:
        for sheet in workbook.sheet_names[:12]:
            frame = workbook.parse(sheet, nrows=10001)
            if len(frame) > 10000:
                raise ValueError("Excel 每个工作表最多支持 10000 行")
            summary = frame.describe(include="all").fillna("").to_csv() if not frame.empty else ""
            preview = frame.head(20).to_csv(index=False)
            if cite_rows:
                raw = io.StringIO()
                output = csv.writer(raw, lineterminator="\n")
                headers = [str(name)[:240] for name in frame.columns[:40]]
                for row, values in enumerate(
                    workbook.book[sheet].iter_rows(min_row=1, max_row=21, max_col=min(frame.shape[1], 40), values_only=True),
                    start=1,
                ):
                    if not any(value is not None for value in values):
                        continue
                    cells = [str(value)[:240] if value is not None else "" for value in values]
                    excerpt = "，".join(f"{header}：{cell}" for header, cell in zip(headers, cells) if cell)
                    marker = cite_attachment(path, sheet=sheet, row=row, excerpt=excerpt)
                    output.writerow([f"第 {row} 行 {marker}", *cells])
                preview = raw.getvalue()
            sections.append(
                f"工作表 {sheet}，共 {len(frame)} 行。以下为前 20 行和统计摘要。\n{preview}\n{summary}"
            )
    return "\n\n".join(sections)


def pdf_page_evidence(path: Path, structured_path: Path) -> str:
    if not structured_path.is_file():
        return ""
    pages: dict[int, list[str]] = {}
    try:
        blocks = json.loads(structured_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(blocks, list):
        return ""
    for block in blocks:
        if not isinstance(block, dict):
            continue
        index = block.get("page_idx")
        text = block.get("text") or block.get("table_body") or block.get("latex")
        if type(index) is int and index >= 0 and isinstance(text, str) and text.strip():
            pages.setdefault(index + 1, []).append(text)

    excerpts = []
    remaining = 16000
    for page, items in sorted(pages.items()):
        excerpt = " ".join(items)[:1400]
        if len(excerpt) + 60 > remaining:
            break
        marker = cite_attachment(path, page=page, excerpt=excerpt)
        excerpts.append(f"{marker} 第 {page} 页：{excerpt}")
        remaining -= len(excerpt) + 60
    return "\n".join(excerpts)


def workbook_rows(path: Path, sheet: str, row: int) -> list[tuple]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet not in workbook.sheetnames:
            return []
        worksheet = workbook[sheet]
        if row > (worksheet.max_row or 0):
            return []
        return list(worksheet.iter_rows(
            min_row=max(1, row - 2), max_row=min(worksheet.max_row, row + 2),
            max_col=min(worksheet.max_column or 1, 40), values_only=True,
        ))
    finally:
        workbook.close()


def format_report_markdown(markdown: str) -> str:
    """Separate report metadata fields while preserving Markdown in the body."""
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    title_seen = False
    for token in _MARKDOWN.parse("\n".join(lines)):
        if token.level != 0:
            continue
        if token.type == "heading_open":
            if title_seen:
                break
            title_seen = True
        elif title_seen and token.type == "hr":
            break
        elif title_seen and token.type == "paragraph_open" and token.map:
            start, end = token.map
            for index in range(start + 1, end):
                if _REPORT_FIELD.match(lines[index]):
                    lines[index] = "\n" + lines[index]
    return "\n".join(lines)


def _inline_markup(token, links: set[str]) -> str:
    if not token.children:
        return escape(token.content)
    parts = []
    linked = False
    for child in token.children:
        if child.type == "link_open":
            href = child.attrGet("href")
            linked = href in links
            if linked:
                parts.append(f'<a href={quoteattr(href)} color="#174a3c"><u>')
        elif child.type == "link_close" and linked:
            parts.append("</u></a>")
            linked = False
        elif child.type in {"softbreak", "hardbreak"}:
            parts.append("<br/>")
        elif child.type in {"text", "code_inline", "image", "html_inline"}:
            parts.append(escape(child.content))
    return "".join(parts)


def _paragraph(text: str, style=_BODY):
    return Paragraph(escape(text).replace("\n", "<br/>"), style)


class _ReportTable(LongTable):
    def split(self, availWidth, availHeight):
        # Let ReportLab retry on a fresh page before splitting inside a row.
        if self._frame._atTop:
            return super().split(availWidth, availHeight)

        split_in_row = self.splitInRow
        self.splitInRow = 0
        try:
            parts = super().split(availWidth, availHeight)
        finally:
            self.splitInRow = split_in_row
        for part in parts:
            part.splitInRow = split_in_row
        return parts


def write_report_pdf(markdown_file: Path, pdf_file: Path, links: set[str] | None = None):
    _register_report_font()
    content = markdown_file.read_text(encoding="utf-8")
    allowed_links = {_MARKDOWN.normalizeLink(link) for link in links or ()}
    document = SimpleDocTemplate(str(pdf_file), title="多源研报", leftMargin=42, rightMargin=42)
    story = []
    table_rows = None
    heading = None
    list_item = False
    for token in _MARKDOWN.parse(content):
        match token.type:
            case "heading_open":
                heading = token.tag
            case "heading_close":
                heading = None
            case "list_item_open":
                list_item = True
            case "table_open":
                table_rows = []
            case "tr_open":
                table_rows.append([])
            case "table_close":
                widths = [document.width / len(table_rows[0])] * len(table_rows[0])
                table = _ReportTable(table_rows, colWidths=widths, repeatRows=1, splitInRow=1)
                table.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8f0ed")),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd6d1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]))
                story.extend([table, Spacer(1, 12)])
                table_rows = None
            case "inline":
                markup = _inline_markup(token, allowed_links)
                if table_rows is not None:
                    table_rows[-1].append(Paragraph(markup, _BODY))
                else:
                    story.append(Paragraph(("• " if list_item else "") + markup, _HEADINGS.get(heading, _BODY)))
                    list_item = False
            case "fence" | "code_block" | "html_block":
                story.append(_paragraph(token.content))
            case "hr":
                story.append(Spacer(1, 12))
    document.build(story or [_paragraph(content)])
