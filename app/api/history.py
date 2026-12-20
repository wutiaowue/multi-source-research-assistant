from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from ..services.tasks import TaskService


class ConversationChanges(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=1, max_length=80)
    group: str | None = Field(default=None, min_length=1, max_length=40)
    pinned: StrictBool = False
    archived: StrictBool = False


def history_router(service: TaskService):
    router = APIRouter(prefix="/api/history")

    @router.get("")
    def list_history():
        return {"conversations": service.history.conversations()}

    @router.patch("/{session_id}")
    async def update(session_id: str, changes: ConversationChanges):
        fields = changes.model_dump(exclude_unset=True)
        if not fields:
            raise HTTPException(422, "请指定要修改的会话属性")
        if changes.archived and service.busy(session_id):
            raise HTTPException(409, "请先结束当前任务再归档")
        if not service.history.update_conversation(session_id, fields):
            raise HTTPException(404, "会话不存在")
        return {"id": session_id, **fields}

    @router.delete("/{session_id}")
    async def delete(session_id: str):
        if service.busy(session_id):
            raise HTTPException(409, "请先结束当前任务再删除")
        if not service.delete_conversation(session_id):
            raise HTTPException(404, "会话不存在")
        return {"id": session_id}

    return router
