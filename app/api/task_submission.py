import asyncio
import shutil
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import Field

from ..limits import QUESTION_MAX_CHARS
from ..services.state import DEFAULT_REPLY_STYLE, FINAL_STATES, REPLY_STYLES, ResearchTask, Session
from ..services.tasks import TaskService
from .errors import CodedError
from .task_uploads import MAX_FILES, catalog_unavailable, parse_references, reusable_sources, stage_task_files


def validate_submission(service: TaskService, session_id: str | None, edit_task_id: str | None,
                        file_count: int) -> dict | None:
    original = service.history.get_turn(edit_task_id) if edit_task_id else None
    if edit_task_id and (not original or original["task"]["session_id"] != session_id):
        raise HTTPException(404, "找不到待编辑的消息")
    if edit_task_id and file_count:
        raise HTTPException(422, "编辑消息时沿用原附件")
    if file_count > MAX_FILES:
        raise HTTPException(422, f"每次最多上传 {MAX_FILES} 个附件")

    return original


def submission_session(service: TaskService, session_id: str | None, edit_task_id: str | None):
    sessions, tasks = service.sessions, service.tasks
    session = service.find_session(session_id) if session_id else Session(uuid4().hex)
    if session is None:
        raise CodedError(404, "SESSION_NOT_FOUND", "会话不存在")
    reopening = session_id is not None and session_id not in sessions
    current = tasks.get(session.current)
    replacing = current if current and current.id == edit_task_id and current.state not in FINAL_STATES else None
    if session.changing or (current and not replacing and current.worker and not current.worker.done()):
        raise HTTPException(409, "当前会话已有任务正在运行")
    return session, reopening, replacing


async def queue_submission(
    service: TaskService, question: str, session_id: str | None, files: list[UploadFile] | None,
    edit_task_id: str | None, restore_task_id: str | None, retained_files: list[str] | None,
    reuse_files: str | None, catalog_upload_ids: list[str] | None, reply_style: str, model_id: str,
):
    sessions, history = service.sessions, service.history
    files = files or []
    retained_files = retained_files or []
    catalog_ids = catalog_upload_ids or []
    if not question.strip():
        raise HTTPException(422, "请填写研究问题")
    references = parse_references(reuse_files, session_id)
    file_count = len(files) + len(retained_files) + len(references) + len(catalog_ids)
    original = validate_submission(service, session_id, edit_task_id, file_count)
    reusable = reusable_sources(service, session_id, restore_task_id, retained_files, references, catalog_ids)
    session, reopening, replacing = submission_session(service, session_id, edit_task_id)
    try:
        config = service.prepare_agent(model_id)
    except ValueError:
        raise HTTPException(503, "模型不可用，请检查工作台设置中的密钥和连接配置") from None
    task = ResearchTask(uuid4().hex, session.id, question=question.strip(), reply_style=reply_style,
                        model=config.id, model_config=config)
    folder = service.data_dir / session.id / "uploads" / task.id
    session.changing = True
    if reopening:
        sessions[session.id] = session
    try:
        incoming = await stage_task_files(service.data_dir, task, folder, files, reusable, original, edit_task_id)
        if catalog_ids and history.get_uploads(catalog_ids).keys() != set(catalog_ids):
            raise catalog_unavailable()
        await service.start(task, session, incoming, replacing)
    except (Exception, asyncio.CancelledError):
        if reopening and sessions.get(session.id) is session:
            sessions.pop(session.id)
        shutil.rmtree(folder, ignore_errors=True)
        raise
    finally:
        session.changing = False
    if retained_files:
        service.recalled_files.pop(restore_task_id, None)
    return {**task.snapshot(), **({"replaced_id": replacing.id} if replacing else {})}


def submission_router(service: TaskService):
    router = APIRouter()

    @router.post("/api/tasks", status_code=202)
    async def submit(
        question: Annotated[str, Form(min_length=1, max_length=QUESTION_MAX_CHARS)],
        session_id: Annotated[str | None, Form()] = None,
        files: Annotated[list[UploadFile] | None, File()] = None,
        edit_task_id: Annotated[str | None, Form()] = None,
        restore_task_id: Annotated[str | None, Form()] = None,
        retained_files: Annotated[list[str] | None, Form()] = None,
        reuse_files: Annotated[str | None, Form(max_length=20_000)] = None,
        catalog_upload_ids: Annotated[list[Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]] | None, Form()] = None,
        reply_style: Annotated[str | None, Form()] = None,
        model: Annotated[str | None, Form()] = None,
    ):
        style = reply_style or DEFAULT_REPLY_STYLE
        if style not in REPLY_STYLES:
            raise HTTPException(422, "不支持的回复风格")
        model_id = service.models.default if model is None else model
        if model_id not in service.models.models:
            raise HTTPException(422, "未知模型")
        return await queue_submission(service, question, session_id, files, edit_task_id, restore_task_id,
                                      retained_files, reuse_files, catalog_upload_ids, style, model_id)

    return router
