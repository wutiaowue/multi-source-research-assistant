from fastapi import APIRouter, HTTPException, Query
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from ..services.tasks import TaskService
from .errors import CodedError
from .schema import ConversationResponse, HistoryResponse


class HistoryCompression(GZipMiddleware):
    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "GET" and scope["path"] == "/api/history":
            await super().__call__(scope, receive, send)
        else:
            await self.app(scope, receive, send)


class ConversationChanges(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=1, max_length=80)
    group: str | None = Field(default=None, min_length=1, max_length=40)
    pinned: StrictBool = False
    archived: StrictBool = False


def history_router(service: TaskService):
    router = APIRouter(prefix="/api/history")

    @router.get("", responses={200: {"model": HistoryResponse}})
    def list_history(
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
        include_markdown: bool = False,
        q: str = Query("", max_length=200),
    ):
        items = service.history.conversations(limit + 1, offset, include_markdown=include_markdown, query=q.strip())
        return {"conversations": items[:limit], "next_offset": offset + limit if len(items) > limit else None}

    @router.get("/{session_id}", responses={200: {"model": ConversationResponse}})
    def conversation(session_id: str):
        items = service.history.conversations(session_id=session_id)
        if not items:
            raise CodedError(404, "SESSION_NOT_FOUND", "会话不存在")
        return items[0]

    @router.patch("/{session_id}")
    async def update(session_id: str, changes: ConversationChanges):
        fields = changes.model_dump(exclude_unset=True)
        if not fields:
            raise HTTPException(422, "请指定要修改的会话属性")
        if changes.archived and service.busy(session_id):
            raise HTTPException(409, "请先结束当前任务再归档")
        if not service.history.update_conversation(session_id, fields):
            raise CodedError(404, "SESSION_NOT_FOUND", "会话不存在")
        return {"id": session_id, **fields}

    @router.delete("/{session_id}")
    async def delete(session_id: str):
        if service.busy(session_id):
            raise HTTPException(409, "请先结束当前任务再删除")
        if not await service.delete_conversation(session_id):
            raise CodedError(404, "SESSION_NOT_FOUND", "会话不存在")
        return {"id": session_id}

    return router
