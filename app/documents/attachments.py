import asyncio
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from openpyxl import load_workbook

from ..evidence import cite_attachment
from .mineru_cloud import parse_document

ATTACHMENT_TYPES = {".pdf", ".doc", ".docx", ".xlsx", ".md", ".txt"}


def write_attachment_cache(path: Path, content: str):
    with TemporaryDirectory(dir=path.parent) as directory:
        temporary = Path(directory) / path.name
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(path)


async def read_attachment(path: Path, structured_path: Path, *, filename: str, mineru_token: str,
                          cloud_slots: asyncio.Semaphore) -> str:
    suffix = path.suffix.lower()
    if suffix in {".pdf", ".doc", ".docx"}:
        async with cloud_slots:
            markdown, structure = await parse_document(path, filename, mineru_token)
        await asyncio.to_thread(write_attachment_cache, structured_path, structure)
        return markdown
    if suffix == ".xlsx":
        return await read_workbook(path)
    return await asyncio.to_thread(path.read_text, encoding="utf-8-sig")


async def read_workbook(path: Path, *, cite_rows: bool = False) -> str:
    sections = []
    for sheet, length, preview, summary, rows in await asyncio.to_thread(_read_workbook, path, cite_rows):
        if cite_rows:
            raw = io.StringIO()
            output = csv.writer(raw, lineterminator="\n")
            for row, cells, excerpt in rows:
                marker = cite_attachment(path, sheet=sheet, row=row, excerpt=excerpt)
                output.writerow([f"第 {row} 行 {marker}", *cells])
            preview = raw.getvalue()
        sections.append(f"工作表 {sheet}，共 {length} 行。以下为前 20 行和统计摘要。\n{preview}\n{summary}")
    return "\n\n".join(sections)


def _read_workbook(path: Path, cite_rows: bool):
    sections = []
    with pd.ExcelFile(path, engine="openpyxl") as workbook:
        for sheet in workbook.sheet_names[:12]:
            frame = workbook.parse(sheet, nrows=10001)
            if len(frame) > 10000:
                raise ValueError("Excel 每个工作表最多支持 10000 行")
            summary = frame.describe(include="all").fillna("").to_csv() if not frame.empty else ""
            preview = "" if cite_rows else frame.head(20).to_csv(index=False)
            rows = []
            if cite_rows:
                headers = [str(name)[:240] for name in frame.columns[:40]]
                for row, values in enumerate(
                    workbook.book[sheet].iter_rows(min_row=1, max_row=21, max_col=min(frame.shape[1], 40), values_only=True),
                    start=1,
                ):
                    if not any(value is not None for value in values):
                        continue
                    cells = [str(value)[:240] if value is not None else "" for value in values]
                    excerpt = "，".join(f"{header}：{cell}" for header, cell in zip(headers, cells) if cell)
                    rows.append((row, cells, excerpt))
            sections.append((sheet, len(frame), preview, summary, rows))
    return sections


async def pdf_page_evidence(path: Path, structured_path: Path) -> str:
    excerpts = []
    for page, excerpt in await asyncio.to_thread(_pdf_excerpts, structured_path):
        marker = cite_attachment(path, page=page, excerpt=excerpt)
        excerpts.append(f"{marker} 第 {page} 页：{excerpt}")
    return "\n".join(excerpts)


def _pdf_excerpts(structured_path: Path) -> list[tuple[int, str]]:
    if not structured_path.is_file():
        return []
    pages: dict[int, list[str]] = {}
    try:
        blocks = json.loads(structured_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(blocks, list):
        return []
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
        excerpts.append((page, excerpt))
        remaining -= len(excerpt) + 60
    return excerpts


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
