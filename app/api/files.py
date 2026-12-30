import re
from html import escape
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, Response

from ..documents.attachments import workbook_rows
from ..limits import WORKBOOK_PREVIEW_ROWS
from ..services.state import REPORT_FILES
from ..services.tasks import TaskService

IDENTIFIER = re.compile(r"[0-9a-f]{32}")


def file_router(service: TaskService):
    router = APIRouter()
    data_dir = service.data_dir

    @router.get("/api/tasks/{task_id}/files/{filename}")
    def download(task_id: str, filename: str, session_id: str | None = None):
        if filename not in REPORT_FILES:
            raise HTTPException(404, "报告文件不存在")
        task = service.snapshot(task_id)
        if task is not None:
            if (task["state"] != "completed" or task.get("mode") == "answer"
                    or (session_id is not None and session_id != task["session_id"])):
                raise HTTPException(404, "报告文件不存在")
            session_id = task["session_id"]
        if not IDENTIFIER.fullmatch(task_id) or not IDENTIFIER.fullmatch(session_id or ""):
            raise HTTPException(404, "报告文件不存在")
        if filename == "report.md" and task and task.get("markdown"):
            return Response(task["markdown"], media_type="text/markdown",
                            headers={"Content-Disposition": 'attachment; filename="report.md"'})
        path = data_dir / session_id / task_id / filename
        if not path.is_file():
            raise HTTPException(404, "报告文件不存在")
        return FileResponse(path, filename=filename)

    @router.get("/api/evidence/{session_id}/{upload_id}/{filename}")
    def open_evidence(
        session_id: str,
        upload_id: str,
        filename: str,
        sheet: Annotated[str, Query(max_length=31)] = "",
        row: Annotated[int | None, Query(ge=1, le=WORKBOOK_PREVIEW_ROWS + 1)] = None,
    ):
        return evidence_response(data_dir, session_id, upload_id, filename, sheet, row)

    return router


def evidence_response(data_dir: Path, session_id: str, upload_id: str, filename: str,
                      sheet: str, row: int | None):
    if not (
        IDENTIFIER.fullmatch(session_id) and IDENTIFIER.fullmatch(upload_id)
        and re.fullmatch(r"[0-7]\.(pdf|xlsx)", filename)
    ):
        raise HTTPException(404, "证据附件不存在")
    path = data_dir / session_id / "uploads" / upload_id / filename
    if not path.resolve().is_relative_to(data_dir.resolve()) or not path.is_file():
        raise HTTPException(404, "证据附件不存在")
    if path.suffix == ".pdf":
        return FileResponse(path, media_type="application/pdf", content_disposition_type="inline",
                            filename=filename, headers={"X-Content-Type-Options": "nosniff"})
    if not sheet or row is None:
        raise HTTPException(422, "请指定工作表和行号")
    try:
        values = workbook_rows(path, sheet, row)
    except Exception as exc:
        raise HTTPException(422, "读取工作表失败") from exc
    if not values:
        raise HTTPException(404, "找不到工作表或行")
    rows = []
    for number, cells in enumerate(values, start=max(1, row - 2)):
        highlight = ' class="selected"' if number == row else ""
        data = "".join(f"<td>{escape(str(cell)) if cell is not None else ''}</td>" for cell in cells)
        rows.append(f'<tr{highlight}><th scope="row">{number}</th>{data}</tr>')
    title = f"{escape(sheet)} · 第 {row} 行"
    return HTMLResponse(f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>
body{{font:16px system-ui,sans-serif;background:#fafbf7;color:#1c2d26;margin:24px}}
table{{border-collapse:collapse}}th,td{{border:1px solid #d2ded3;padding:8px 12px;white-space:pre-wrap}}
th{{background:#f3f5ef}}.selected{{background:#e4efe5;outline:2px solid #174a3c;outline-offset:-2px}}
</style></head><body><main><h1>{title}</h1>
<table aria-label="目标行及相邻行">{''.join(rows)}</table></main></body></html>""")
