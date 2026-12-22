import asyncio
from pathlib import Path

from ..data_scope import check_report_scope
from ..documents.reports import format_report_markdown, write_report_pdf
from ..evidence import Evidence
from .state import ResearchTask


def _check_scope(markdown: str, evidence: Evidence) -> str:
    return check_report_scope(format_report_markdown(markdown), evidence)


async def deliver_report(task: ResearchTask, result: str, evidence: Evidence, public_base_url: str, data_dir: Path):
    if not result.strip():
        raise ValueError("模型未返回报告正文")
    task.publish("scope", "正在核对关键数字的时间、单位和统计口径")
    result = await asyncio.to_thread(_check_scope, result, evidence)
    result, index = evidence.resolve(result)
    task.publish("export", "正在生成 Markdown 和 PDF")
    destination = data_dir / task.session_id / task.id
    destination.mkdir(parents=True, exist_ok=True)
    markdown = destination / "report.md"
    await asyncio.to_thread(markdown.write_text, result, encoding="utf-8")
    await asyncio.to_thread(
        write_report_pdf, markdown, destination / "report.pdf", {item["url"] for item in index.values()},
        public_base_url=public_base_url,
    )
    task.markdown = result
    task.markdown_normalized = True
    task.evidence = index
    task.settle("completed", "报告已生成")
