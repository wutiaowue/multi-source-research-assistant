import asyncio
import re
import shutil
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.datastructures import Headers

from ..documents.attachments import ATTACHMENT_TYPES
from ..limits import QUESTION_MAX_CHARS
from ..services.state import FINAL_STATES, ResearchTask, Session
from ..services.tasks import TaskService
from .errors import CodedError
from .origin import valid_origin
from .schema import ResearchTaskResponse, TaskQueueResponse

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_FILES = 8
MAX_REQUEST_BYTES = MAX_FILE_BYTES * MAX_FILES + 1024 * 1024
MAX_SESSION_UPLOAD_BYTES = 200 * 1024 * 1024
UPLOAD_CHUNK_BYTES = 1024 * 1024


class UploadSizeLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != "/api/tasks":
            await self.app(scope, receive, send)
            return
        detail = "任务上传请求超出大小限制"
        length = Headers(scope=scope).get("content-length", "")
        if length.isdecimal() and int(length) > MAX_REQUEST_BYTES:
            await JSONResponse({"detail": detail}, status_code=413)(scope, receive, send)
            return
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_REQUEST_BYTES:
                raise HTTPException(413, detail)
            return message

        await self.app(scope, limited_receive, send)


def remaining_upload_space(folder):
    total = sum(
        path.stat().st_size for path in folder.glob("*/*")
        if path.stem.isdecimal() and path.suffix in ATTACHMENT_TYPES and path.is_file()
    )
    return MAX_SESSION_UPLOAD_BYTES - total


class SessionRequest(BaseModel):
    session_id: str | None = None


def task_router(service: TaskService):
    router = APIRouter()
    sessions, tasks, history = service.sessions, service.tasks, service.history

    @router.get("/api/tasks", response_model=TaskQueueResponse)
    async def queue(state: str = "queued,running"):
        states = set(state.split(","))
        if not states <= {"queued", "running"}:
            raise HTTPException(422, "仅支持查询排队中和运行中的任务")
        return {"tasks": [
            {"id": task.id, "session_id": task.session_id, "state": task.state,
             "sent_at": task.sent_at, "question": task.question[:40]}
            for task in tasks.values() if task.state in states
        ]}

    @router.post("/api/tasks", status_code=202)
    async def submit(
        question: Annotated[str, Form(min_length=1, max_length=QUESTION_MAX_CHARS)],
        session_id: Annotated[str | None, Form()] = None,
        files: Annotated[list[UploadFile] | None, File()] = None,
        edit_task_id: Annotated[str | None, Form()] = None,
        restore_task_id: Annotated[str | None, Form()] = None,
        retained_files: Annotated[list[str] | None, Form()] = None,
    ):
        files = files or []
        retained_files = retained_files or []
        if not question.strip():
            raise HTTPException(422, "请填写研究问题")
        original = history.get_turn(edit_task_id) if edit_task_id else None
        if edit_task_id and (not original or original["task"]["session_id"] != session_id):
            raise HTTPException(404, "找不到待编辑的消息")
        if edit_task_id and (files or retained_files):
            raise HTTPException(422, "编辑消息时沿用原附件")
        session = sessions.get(session_id) if session_id else Session(uuid4().hex)
        if session is None and original:
            session = Session(session_id)
        if session is None:
            raise CodedError(404, "SESSION_NOT_FOUND", "会话不存在")
        current = tasks.get(session.current)
        replacing = current if current and current.id == edit_task_id and current.state not in FINAL_STATES else None
        if session.changing or (current and not replacing and current.worker and not current.worker.done()):
            raise HTTPException(409, "当前会话已有任务正在运行")
        try:
            service.prepare_agent()
        except ValueError as exc:
            raise HTTPException(503, str(exc)) from exc

        task = ResearchTask(uuid4().hex, session.id, question=question.strip())
        incoming: dict[str, Path] = {}
        folder = service.data_dir / session.id / "uploads" / task.id
        session.changing = True
        try:
            if len(files) + len(retained_files) > MAX_FILES:
                raise HTTPException(422, f"每次最多上传 {MAX_FILES} 个附件")
            remaining = await asyncio.to_thread(remaining_upload_space, folder.parent) if files or retained_files else 0
            if original:
                task.upload_id = original.get("upload_id", edit_task_id)
                for index, name in enumerate(original["attachments"]):
                    path = folder.parent / task.upload_id / f"{index}{Path(name).suffix.lower()}"
                    if not path.is_file():
                        raise HTTPException(409, "原消息附件已不可用")
                    incoming[name] = path
            if retained_files:
                saved = service.recalled_files.get(restore_task_id, {})
                for name in retained_files:
                    if name not in saved or not saved[name].is_file():
                        raise HTTPException(409, "撤回的附件不可用，请重新上传")
                    remaining -= saved[name].stat().st_size
                    if remaining < 0:
                        raise HTTPException(413, "会话附件超过存储配额")
                    folder.mkdir(parents=True, exist_ok=True)
                    path = folder / f"{len(incoming)}{saved[name].suffix}"
                    shutil.copyfile(saved[name], path)
                    incoming[name] = path
            for upload in files:
                filename = (upload.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
                suffix = Path(filename).suffix.lower()
                if suffix not in ATTACHMENT_TYPES or len(filename) > 180 or re.search(r"[\x00-\x1f]", filename):
                    raise HTTPException(422, "附件名称或文件类型无效")
                if filename in incoming:
                    raise HTTPException(422, "本次上传包含重名文件")
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / f"{len(incoming)}{suffix}"
                size = 0
                with path.open("wb") as output:
                    while chunk := await upload.read(UPLOAD_CHUNK_BYTES):
                        size += len(chunk)
                        remaining -= len(chunk)
                        if size > MAX_FILE_BYTES:
                            raise HTTPException(413, "单个附件不得超过 20 MB")
                        if remaining < 0:
                            raise HTTPException(413, "会话附件超过存储配额")
                        output.write(chunk)
                incoming[filename] = path
            await service.start(task, session, incoming, replacing)
        except (Exception, asyncio.CancelledError):
            shutil.rmtree(folder, ignore_errors=True)
            raise
        finally:
            session.changing = False
        if retained_files:
            service.recalled_files.pop(restore_task_id, None)
        return {**task.snapshot(), **({"replaced_id": replacing.id} if replacing else {})}

    @router.post("/api/tasks/{task_id}/recall")
    async def recall(task_id: str):
        task = tasks.get(task_id)
        if not task or task.state in FINAL_STATES:
            raise HTTPException(409, "任务已结束，无法撤回")
        session = sessions[task.session_id]
        if session.current != task_id or session.changing:
            raise HTTPException(409, "当前消息已变更")
        session.changing = True
        try:
            await service.recall(task, session)
        finally:
            session.changing = False
        return {"id": task_id}

    @router.get("/api/tasks/{task_id}", responses={200: {"model": ResearchTaskResponse}})
    def status(task_id: str):
        snapshot = service.snapshot(task_id)
        if snapshot is None:
            raise CodedError(404, "TASK_NOT_FOUND", "任务不存在")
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
        if not valid_origin(websocket):
            await websocket.close(code=1008)
            return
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
