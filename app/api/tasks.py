import asyncio
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from ..services.state import FINAL_STATES
from ..services.tasks import TaskService
from ..uploads import stored_attachment
from .errors import CodedError
from .origin import valid_origin
from .schema import ResearchTaskResponse, TaskQueueResponse, UploadCatalogResponse
from .task_submission import submission_router


class SessionRequest(BaseModel):
    session_id: str | None = None


def task_router(service: TaskService):
    router = APIRouter()
    router.include_router(submission_router(service))
    sessions, tasks, history = service.sessions, service.tasks, service.history

    @router.get("/api/uploads", response_model=UploadCatalogResponse)
    def list_uploads(limit: Annotated[int, Query(ge=1, le=100)] = 30, offset: Annotated[int, Query(ge=0)] = 0):
        rows = history.uploads_page(limit + 1, offset)
        uploads = [
            {"upload_id": row["upload_id"], "session_id": row["session_id"], "name": row["filename"],
             "size": row["size"], "created_at": row["created_at"]}
            for row in rows[:limit]
            if stored_attachment(service.data_dir, row["session_id"], row["storage_id"],
                                 row["file_index"], row["filename"]) is not None
        ]
        return {"uploads": uploads, "next_offset": offset + limit if len(rows) > limit else None}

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
        await stream_progress(service, websocket, task_id)

    return router


async def stream_progress(service: TaskService, websocket: WebSocket, task_id: str):
    if not valid_origin(websocket):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    task = service.tasks.get(task_id)
    if task is None:
        snapshot = service.history.get(task_id)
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
