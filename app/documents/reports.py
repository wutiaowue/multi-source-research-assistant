import os
import re
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from markdown_it import MarkdownIt
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

_MARKDOWN = MarkdownIt("commonmark").enable("table")
_REPORT_FIELD = re.compile(r"^ {0,3}\*\*[^*\n]+?(?:\*\*[ \t]*[：:]|[：:]\*\*)")
_FONT = "ResearchReportCJK"


def _register_report_font():
    if _FONT in pdfmetrics.getRegisteredFontNames():
        return
    if font_file := os.getenv("REPORT_FONT"):
        pdfmetrics.registerFont(TTFont(_FONT, font_file))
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


def visible_length(markdown: str) -> int:
    """Count rendered non-whitespace characters, including link labels but not destinations."""
    text = []
    for token in _MARKDOWN.parse(markdown):
        if token.type == "inline":
            text.extend(child.content for child in token.children if child.type in {"text", "code_inline", "image"})
        elif token.type in {"fence", "code_block", "html_block"}:
            text.append(token.content)
    return len(re.sub(r"\s", "", "".join(text)))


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


def _inline_markup(token, links: dict[str, str]) -> str:
    if not token.children:
        return escape(token.content)
    parts = []
    linked = False
    for child in token.children:
        if child.type == "link_open":
            href = child.attrGet("href")
            linked = href in links
            if linked:
                parts.append(f'<a href={quoteattr(links[href])} color="#174a3c"><u>')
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


def report_story(content: str, width: float, allowed_links: dict[str, str]):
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
                widths = [width / len(table_rows[0])] * len(table_rows[0])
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
    return story


def write_report_pdf(markdown_file: Path, pdf_file: Path, links: set[str] | None = None, *, public_base_url=""):
    _register_report_font()
    content = markdown_file.read_text(encoding="utf-8")
    allowed_links = {}
    for link in links or ():
        normalized = _MARKDOWN.normalizeLink(link)
        if normalized.startswith("/api/evidence/"):
            if public_base_url:
                allowed_links[normalized] = public_base_url.rstrip("/") + normalized
        else:
            allowed_links[normalized] = normalized
    document = SimpleDocTemplate(str(pdf_file), title="多源研报", leftMargin=42, rightMargin=42)
    story = report_story(content, document.width, allowed_links)
    document.build(story or [_paragraph(content)])
