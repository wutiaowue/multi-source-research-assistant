import asyncio
import logging
import re
import shutil
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from .config import ROOT, Settings
from .data_scope import check_report_scope
from .documents import ATTACHMENT_TYPES, format_report_markdown, workbook_rows, write_report_pdf
from .evidence import Evidence, current_evidence
from .history import TaskHistory
from .research import SOURCE_LABELS, active_sources, attachments, build_agent
from .voice import transcribe_voice

logger = logging.getLogger(__name__)
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_FILES = 8
FINAL_STATES = {"completed", "cancelled", "failed"}
REPORT_FILES = {"report.md", "report.pdf"}
IDENTIFIER = re.compile(r"[0-9a-f]{32}")


class SessionRequest(BaseModel):
    session_id: str | None = None


@dataclass
class Session:
    id: str
    files: dict[str, Path] = field(default_factory=dict)
    current: str | None = None
    evidence: Evidence = field(default_factory=Evidence)


@dataclass
class ResearchTask:
    id: str
    session_id: str
    state: str = "queued"
    events: list[dict] = field(default_factory=list)
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    worker: asyncio.Task | None = None
    markdown: str = ""
    question: str = ""
    time_range: str = ""
    sources: list[str] = field(default_factory=list)
    attachments: list[str] = field(default_factory=list)
    evidence: dict[str, dict[str, str]] = field(default_factory=dict)

    def publish(self, kind: str, message: str):
        self.events.append({"kind": kind, "message": message})
        self.changed.set()

    def settle(self, state: str, message: str):
        if self.state not in FINAL_STATES:
            self.state = state
            self.publish(state, message)

    def snapshot(self):
        return {
            "id": self.id, "session_id": self.session_id, "state": self.state, "events": self.events,
            "markdown": self.markdown, "files": sorted(REPORT_FILES) if self.state == "completed" else [],
            "evidence": self.evidence,
        }

    def turn(self):
        return {
            "question": self.question, "timeRange": self.time_range, "sources": self.sources,
            "attachments": self.attachments, "task": self.snapshot(),
        }


def create_app(*, data_dir: Path = ROOT / "workspace-data", agent_factory=build_agent, settings=None):
    sessions: dict[str, Session] = {}
    tasks: dict[str, ResearchTask] = {}
    settings = settings or Settings.load()
    checkpointer = InMemorySaver()
    agent = None
    history = TaskHistory(data_dir / "history.sqlite3")
    stopping = False

    @asynccontextmanager
    async def lifespan(_app):
        nonlocal stopping
        stopping = False
        history.start()
        yield
        stopping = True
        pending = [task.worker for task in tasks.values() if task.worker and not task.worker.done()]
        for worker in pending:
            worker.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in tasks.values():
            if task.state not in FINAL_STATES:
                task.settle("failed", "服务已停止，任务中断。")
                history.save(task.turn())

    app = FastAPI(title="多源研报助手", lifespan=lifespan)
    app.add_api_websocket_route("/ws/voice/transcribe", transcribe_voice)

    async def execute(task: ResearchTask, session: Session, base_url: str):
        attachment_context = attachments.set(dict(session.files))
        source_context = active_sources.set(frozenset(task.sources))
        evidence = session.evidence
        evidence_context = current_evidence.set(evidence)
        task.state = "running"
        task.publish("running", "开始分析研究问题")
        try:
            history.save(task.turn())
            selected = "、".join(SOURCE_LABELS[source] for source in task.sources) or "仅使用附件或会话已有材料"
            time_scope = f"\n已确认的时间范围：{task.time_range}" if task.time_range else ""
            message = (
                f"本轮允许使用的来源：{selected}\n附件：{', '.join(session.files) or '无'}"
                f"{time_scope}\n\n研究问题：{task.question}"
            )
            config = {"configurable": {"thread_id": session.id}, "recursion_limit": 65}
            result = ""
            async with asyncio.timeout(300):
                async for part in agent.astream(
                    {"messages": [{"role": "user", "content": message}]},
                    config=config, stream_mode=["updates", "values"], subgraphs=True, version="v2",
                ):
                    if part["type"] == "updates":
                        for node, update in part["data"].items():
                            if not isinstance(update, dict):
                                continue
                            for item in update.get("messages", []):
                                for call in getattr(item, "tool_calls", []):
                                    label = call["args"].get("subagent_type") if call["name"] == "task" else call["name"]
                                    task.publish("tool", f"正在调用 {label or call['name']}")
                            if node == "tools":
                                task.publish("tool_result", "已收到工具结果")
                    if part["type"] == "values" and not part["ns"]:
                        messages = part["data"].get("messages", [])
                        if messages and isinstance(messages[-1], AIMessage):
                            result = messages[-1].text
                if not result.strip():
                    raise ValueError("模型未返回报告正文")
                task.publish("scope", "正在核对关键数字的时间、单位和统计口径")
                result = check_report_scope(format_report_markdown(result), evidence)
                result, index = evidence.resolve(result, base_url)
                task.publish("export", "正在生成 Markdown 和 PDF")
                destination = data_dir / session.id / task.id
                destination.mkdir(parents=True, exist_ok=True)
                markdown = destination / "report.md"
                markdown.write_text(result, encoding="utf-8")
                await asyncio.to_thread(
                    write_report_pdf, markdown, destination / "report.pdf", {item["url"] for item in index.values()},
                )
                task.markdown = result
                task.evidence = index
                task.settle("completed", "报告已生成")
        except asyncio.CancelledError:
            if stopping:
                task.settle("failed", "服务已停止，任务中断。")
            else:
                task.settle("cancelled", "任务已取消")
            raise
        except TimeoutError:
            task.settle("failed", "任务超过执行时限")
        except Exception:
            logger.exception("Research task %s failed", task.id)
            task.settle("failed", "研搜任务失败，请检查模型连接和服务日志")
        finally:
            active_sources.reset(source_context)
            attachments.reset(attachment_context)
            current_evidence.reset(evidence_context)
            history.save(task.turn())

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "services": {
                "deepseek": bool(settings.deepseek_key),
                "web": bool(settings.tavily_key),
                "database": bool(settings.mysql_password),
                "knowledge": bool(settings.ragflow_key and settings.ragflow_url),
            },
        }

    @app.post("/api/tasks", status_code=202)
    async def submit(
        request: Request,
        question: Annotated[str, Form(min_length=1, max_length=6000)],
        sources: Annotated[list[str], Form()] = [],
        session_id: Annotated[str | None, Form()] = None,
        files: Annotated[list[UploadFile], File()] = [],
        time_range: Annotated[str, Form(max_length=200)] = "",
    ):
        nonlocal agent
        if not question.strip() or any(source not in SOURCE_LABELS for source in sources):
            raise HTTPException(422, "请填写研究问题并选择有效来源")
        session = sessions.get(session_id) if session_id else Session(uuid4().hex)
        if session is None:
            raise HTTPException(404, "会话不存在")
        if session.current:
            current = tasks[session.current]
            if current.state not in FINAL_STATES or (current.worker and not current.worker.done()):
                raise HTTPException(409, "当前会话已有任务正在运行")
        if agent is None:
            try:
                agent = agent_factory(settings, checkpointer)
            except ValueError as exc:
                raise HTTPException(503, str(exc)) from exc

        task = ResearchTask(
            uuid4().hex, session.id, question=question.strip(), time_range=time_range.strip(),
            sources=list(dict.fromkeys(sources)),
        )
        tasks[task.id] = task
        previous = session.current
        session.current = task.id
        incoming: dict[str, Path] = {}
        folder = data_dir / session.id / "uploads" / task.id
        try:
            if len(files) > MAX_FILES:
                raise HTTPException(422, f"每次最多上传 {MAX_FILES} 个附件")
            for upload in files:
                filename = (upload.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
                suffix = Path(filename).suffix.lower()
                if suffix not in ATTACHMENT_TYPES or len(filename) > 180 or re.search(r"[\x00-\x1f]", filename):
                    raise HTTPException(422, "附件名称或文件类型无效")
                if filename in incoming:
                    raise HTTPException(422, "本次上传包含重名文件")
                payload = await upload.read(MAX_FILE_BYTES + 1)
                if len(payload) > MAX_FILE_BYTES:
                    raise HTTPException(413, "单个附件不得超过 20 MB")
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / f"{len(incoming)}{suffix}"
                path.write_bytes(payload)
                incoming[filename] = path
            task.attachments = list(incoming)
            task.publish("queued", "任务已提交")
            history.save(task.turn())
        except (Exception, asyncio.CancelledError):
            shutil.rmtree(folder, ignore_errors=True)
            tasks.pop(task.id)
            session.current = previous
            raise
        session.files.update(incoming)
        sessions[session.id] = session
        task.worker = asyncio.create_task(execute(task, session, str(request.base_url)))
        return task.snapshot()

    @app.get("/api/history")
    def list_history():
        return {"conversations": history.conversations()}

    @app.get("/api/tasks/{task_id}")
    def status(task_id: str):
        task = tasks.get(task_id)
        snapshot = task.snapshot() if task else history.get(task_id)
        if snapshot is None:
            raise HTTPException(404, "任务不存在")
        return snapshot

    @app.post("/api/tasks/{task_id}/cancel")
    async def cancel(task_id: str):
        task = tasks.get(task_id)
        if task is None:
            snapshot = history.get(task_id)
            if snapshot is None:
                raise HTTPException(404, "任务不存在")
            return snapshot
        if task.state not in FINAL_STATES:
            task.settle("cancelled", "任务已取消")
            history.save(task.turn())
            task.worker.cancel()
            await asyncio.gather(task.worker, return_exceptions=True)
        return task.snapshot()

    @app.websocket("/ws/{task_id}")
    async def progress(websocket: WebSocket, task_id: str):
        await websocket.accept()
        task = tasks.get(task_id)
        if task is None:
            snapshot = history.get(task_id)
            if snapshot:
                await websocket.send_json(snapshot)
            await websocket.close(code=1000 if snapshot else 1008)
            return
        try:
            while True:
                task.changed.clear()
                snapshot = task.snapshot()
                await websocket.send_json(snapshot)
                if snapshot["state"] in FINAL_STATES:
                    await websocket.close()
                    return
                try:
                    await asyncio.wait_for(task.changed.wait(), 15)
                except TimeoutError:
                    continue
        except WebSocketDisconnect:
            pass

    @app.get("/api/tasks/{task_id}/files/{filename}")
    def download(task_id: str, filename: str, session_id: str | None = None):
        if filename not in REPORT_FILES:
            raise HTTPException(404, "报告文件不存在")
        live_task = tasks.get(task_id)
        task = live_task.snapshot() if live_task else history.get(task_id)
        if task is not None:
            if task["state"] != "completed" or (session_id is not None and session_id != task["session_id"]):
                raise HTTPException(404, "报告文件不存在")
            session_id = task["session_id"]
        if not IDENTIFIER.fullmatch(task_id) or not IDENTIFIER.fullmatch(session_id or ""):
            raise HTTPException(404, "报告文件不存在")
        folder = data_dir / session_id / task_id
        if not all((folder / name).is_file() for name in REPORT_FILES):
            raise HTTPException(404, "报告文件不存在")
        return FileResponse(folder / filename, filename=filename)

    @app.get("/api/evidence/{session_id}/{upload_id}/{filename}")
    def open_evidence(
        session_id: str,
        upload_id: str,
        filename: str,
        sheet: Annotated[str, Query(max_length=31)] = "",
        row: Annotated[int | None, Query(ge=1, le=21)] = None,
    ):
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

    return app


app = create_app()
