import os
import re
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
from markdown_it import MarkdownIt
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from .mineru_cloud import parse_document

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


def read_workbook(path: Path) -> str:
    sections = []
    with pd.ExcelFile(path, engine="openpyxl") as workbook:
        for sheet in workbook.sheet_names[:12]:
            frame = workbook.parse(sheet, nrows=10001)
            if len(frame) > 10000:
                raise ValueError("Excel 每个工作表最多支持 10000 行")
            summary = frame.describe(include="all").fillna("").to_csv() if not frame.empty else ""
            sections.append(
                f"工作表 {sheet}，共 {len(frame)} 行。以下为前 20 行和统计摘要。\n"
                f"{frame.head(20).to_csv(index=False)}\n{summary}"
            )
    return "\n\n".join(sections)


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


def _inline_text(token) -> str:
    if not token.children:
        return token.content
    return "".join(
        "\n" if child.type in {"softbreak", "hardbreak"} else child.content
        for child in token.children
        if child.type in {"text", "code_inline", "image", "softbreak", "hardbreak", "html_inline"}
    )


def _paragraph(text: str, style=_BODY):
    return Paragraph(escape(text).replace("\n", "<br/>"), style)


def write_report_pdf(markdown_file: Path, pdf_file: Path):
    _register_report_font()
    content = markdown_file.read_text(encoding="utf-8")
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
                table = LongTable(table_rows, colWidths=widths, repeatRows=1, splitInRow=1)
                table.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8f0ed")),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd6d1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]))
                story.extend([table, Spacer(1, 12)])
                table_rows = None
            case "inline":
                text = _inline_text(token)
                if table_rows is not None:
                    table_rows[-1].append(_paragraph(text))
                else:
                    story.append(_paragraph(("• " if list_item else "") + text, _HEADINGS.get(heading, _BODY)))
                    list_item = False
            case "fence" | "code_block" | "html_block":
                story.append(_paragraph(token.content))
            case "hr":
                story.append(Spacer(1, 12))
    document.build(story or [_paragraph(content)])
