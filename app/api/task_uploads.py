import asyncio
import re
import shutil
from pathlib import Path
from typing import Annotated

from fastapi import HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from starlette.datastructures import Headers

from ..documents.attachments import ATTACHMENT_TYPES
from ..services.state import FINAL_STATES, ResearchTask
from ..services.tasks import TaskService
from ..uploads import stored_attachment
from .errors import CodedError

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


class AttachmentReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
    name: Annotated[str, Field(min_length=1, max_length=180)]


attachment_references = TypeAdapter(Annotated[list[AttachmentReference], Field(max_length=MAX_FILES)])


def historical_attachment_path(data_dir: Path, turn: dict, index: int) -> Path | None:
    task = turn["task"]
    return stored_attachment(data_dir, task["session_id"], turn.get("upload_id") or task["id"],
                             index, turn["attachments"][index])


def catalog_unavailable() -> CodedError:
    return CodedError(409, "ATTACHMENT_UNAVAILABLE", "附件库中的文件不可用，请重新选择附件")


def stage_saved_attachments(sources: list[tuple[str, Path]], folder: Path, remaining: int):
    staged: dict[str, Path] = {}
    for name, source in sources:
        if name in staged:
            raise HTTPException(422, "本次上传包含重名文件")
        try:
            size = source.stat().st_size
            if size > MAX_FILE_BYTES:
                raise HTTPException(413, "单个附件不得超过 20 MB")
            remaining -= size
            if remaining < 0:
                raise HTTPException(413, "会话附件超过存储配额")
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{len(staged)}{source.suffix}"
            shutil.copyfile(source, path)
        except OSError as exc:
            raise CodedError(409, "ATTACHMENT_UNAVAILABLE", "历史或撤回的附件不可用，请重新选择附件") from exc
        staged[name] = path
    return staged, remaining


def parse_references(raw: str | None, session_id: str | None) -> list[AttachmentReference]:
    try:
        references = attachment_references.validate_json(raw) if raw is not None else []
    except ValidationError as exc:
        raise HTTPException(422, "历史附件选择无效") from exc
    if references and not session_id:
        raise HTTPException(422, "请在原会话中复用附件")
    return references


def reusable_sources(service: TaskService, session_id: str | None, restore_task_id: str | None,
                     retained_files: list[str], references: list[AttachmentReference],
                     catalog_ids: list[str]) -> list[tuple[str, Path]]:
    history = service.history
    saved = service.get_recalled_files(restore_task_id)
    reusable = []
    for name in retained_files:
        if name not in saved or not saved[name].is_file():
            raise HTTPException(409, "撤回的附件不可用，请重新上传")
        reusable.append((name, saved[name]))
    if references:
        for reference in references:
            source = history.get_turn(reference.task_id)
            if (
                not source or source["task"]["session_id"] != session_id
                or source["task"]["state"] not in FINAL_STATES or reference.name not in source["attachments"]
            ):
                raise CodedError(409, "ATTACHMENT_UNAVAILABLE", "该附件不在当前会话的历史中")
            index = source["attachments"].index(reference.name)
            path = historical_attachment_path(service.data_dir, source, index)
            if path is None:
                raise CodedError(409, "ATTACHMENT_UNAVAILABLE", "历史附件不可用，请重新选择附件")
            reusable.append((reference.name, path))
    if catalog_ids:
        indexed = history.get_uploads(catalog_ids)
        for upload_id in catalog_ids:
            row = indexed.get(upload_id)
            if row is None:
                raise catalog_unavailable()
            path = stored_attachment(service.data_dir, row["session_id"], row["storage_id"],
                                     row["file_index"], row["filename"])
            if path is None:
                raise catalog_unavailable()
            reusable.append((row["filename"], path))
    return reusable


async def save_upload(upload: UploadFile, folder: Path, incoming: dict[str, Path], remaining: int) -> int:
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
    return remaining


async def stage_task_files(data_dir: Path, task: ResearchTask, folder: Path, files: list[UploadFile],
                           reusable: list[tuple[str, Path]], original: dict | None,
                           edit_task_id: str | None) -> dict[str, Path]:
    incoming: dict[str, Path] = {}
    remaining = await asyncio.to_thread(remaining_upload_space, folder.parent) if files or reusable else 0
    if original:
        task.upload_id = original.get("upload_id", edit_task_id)
        for index, name in enumerate(original["attachments"]):
            path = historical_attachment_path(data_dir, original, index)
            if path is None:
                raise HTTPException(409, "原消息附件已不可用")
            incoming[name] = path
    if reusable:
        staging = asyncio.create_task(asyncio.to_thread(stage_saved_attachments, reusable, folder, remaining))
        try:
            incoming, remaining = await asyncio.shield(staging)
        except asyncio.CancelledError:
            await asyncio.gather(staging, return_exceptions=True)
            raise
    for upload in files:
        remaining = await save_upload(upload, folder, incoming, remaining)
    return incoming
