import asyncio
import logging

from langchain_core.tools import tool

from ..config import Settings
from ..documents.attachments import pdf_page_evidence, read_attachment, read_workbook, write_attachment_cache
from ..documents.mineru_cloud import MinerUCloudError
from ..evidence import current_evidence
from ..services.context import attachments, current_task, evidence_gap

logger = logging.getLogger(__name__)
MAX_ATTACHMENT_TEXT_CHARS = 24000


def attachment_tool(settings: Settings):
    cloud_slots = asyncio.Semaphore(2)

    @tool
    async def read_uploaded_file(filename: str) -> str:
        """按附件清单中的准确文件名，读取本次任务或当前会话的附件。"""
        path = attachments.get().get(filename)
        if path is None:
            return "找不到该附件，请使用任务所列的文件名。"
        task = current_task.get()
        task.publish("file", f"正在读取附件 {filename}", filename=filename, phase="parsing")
        try:
            structured = path.with_name(f"{path.name}.structure.json")
            cached = path.with_name(f"{path.name}.text.md")
            if path.suffix == ".xlsx":
                text = await read_workbook(path, cite_rows=True)
            elif cached.exists():
                text = await asyncio.to_thread(cached.read_text, encoding="utf-8")
            else:
                text = await read_attachment(
                    path, structured, filename=filename, mineru_token=settings.mineru_token, cloud_slots=cloud_slots,
                )
                await asyncio.to_thread(write_attachment_cache, cached, text)
            if path.suffix == ".pdf":
                excerpts = await pdf_page_evidence(path, structured)
                if excerpts:
                    text = f"可引用的 PDF 页码及摘录：\n{excerpts}\n\n原始解析正文：\n{text}"
            elif path.suffix in {".md", ".txt", ".doc", ".docx"} and text.strip():
                marker = current_evidence.get().add_material(f"附件 {filename}", text[:23000])
                text = f"附件来源编号 {marker}\n{text}"
        except MinerUCloudError as exc:
            task.publish("file", f"附件读取失败：{filename}", filename=filename, phase="failed")
            return evidence_gap(str(exc))
        except Exception:
            logger.warning("Attachment parsing failed for format %s", path.suffix)
            task.publish("file", f"附件读取失败：{filename}", filename=filename, phase="failed")
            return evidence_gap("附件读取失败，请检查文件格式和内容。")
        task.publish("file", f"已读取附件 {filename}", filename=filename, phase="done")
        suffix = "\n[内容超出读取上限]" if len(text) > MAX_ATTACHMENT_TEXT_CHARS else ""
        return text[:MAX_ATTACHMENT_TEXT_CHARS] + suffix

    return read_uploaded_file
