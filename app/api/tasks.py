import asyncio
import re
import shutil
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from ..documents.attachments import ATTACHMENT_TYPES
from ..services.state import FINAL_STATES, ResearchTask, Session
from ..services.tasks import TaskService

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_FILES = 8


class SessionRequest(BaseModel):
    session_id: str | None = None


def task_router(service: TaskService):
    router = APIRouter()
    sessions, tasks, history = service.sessions, service.tasks, service.history

    @router.post("/api/tasks", status_code=202)
    async def submit(
        request: Request,
        question: Annotated[str, Form(min_length=1, max_length=6000)],
        session_id: Annotated[str | None, Form()] = None,
        files: Annotated[list[UploadFile], File()] = [],
    ):
        if not question.strip():
            raise HTTPException(422, "请填写研究问题")
        session = sessions.get(session_id) if session_id else Session(uuid4().hex)
        if session is None:
            raise HTTPException(404, "会话不存在")
        if session.current:
            current = tasks[session.current]
            if current.state not in FINAL_STATES or (current.worker and not current.worker.done()):
                raise HTTPException(409, "当前会话已有任务正在运行")
        try:
            service.prepare_agent()
        except ValueError as exc:
            raise HTTPException(503, str(exc)) from exc

        task = ResearchTask(uuid4().hex, session.id, question=question.strip())
        tasks[task.id] = task
        previous = session.current
        session.current = task.id
        incoming: dict[str, Path] = {}
        folder = service.data_dir / session.id / "uploads" / task.id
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
        task.worker = asyncio.create_task(service.execute(task, session, str(request.base_url)))
        return task.snapshot()

    @router.get("/api/history")
    def list_history():
        return {"conversations": history.conversations()}

    @router.get("/api/tasks/{task_id}")
    def status(task_id: str):
        snapshot = service.snapshot(task_id)
        if snapshot is None:
            raise HTTPException(404, "任务不存在")
        return snapshot

    @router.post("/api/tasks/{task_id}/cancel")
    async def cancel(task_id: str):
        task = tasks.get(task_id)
        if task is None:
            return status(task_id)
        await service.cancel(task)
        return task.snapshot()

    @router.websocket("/ws/{task_id}")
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

    return router
