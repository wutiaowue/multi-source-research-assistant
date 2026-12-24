import json
import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from . import history_reads
from .history_schema import ATTACHMENT_STORAGE, SCHEMA_VERSION, dump_turn, load_turn, mark_orphan, migrate_schema
from .uploads import stored_attachment

logger = logging.getLogger(__name__)
READY_UPLOADS = f"""
    SELECT uploads.* FROM uploads
    WHERE deleted_at IS NULL AND EXISTS (
        SELECT 1 FROM tasks WHERE tasks.session_id = uploads.session_id
        AND {ATTACHMENT_STORAGE} = uploads.storage_id AND state IN ('completed', 'cancelled', 'failed')
    )
"""


class TaskHistory:
    def __init__(self, path: Path):
        self.path = path

    def start(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("BEGIN IMMEDIATE")
            version = migrate_schema(db)
            if version < 3:
                for (raw,) in db.execute("""
                    SELECT turn FROM tasks WHERE json_array_length(turn, '$.attachments') > 0 ORDER BY position
                """):
                    self.index_uploads(db, json.loads(raw))
            unfinished = db.execute("SELECT id, turn FROM tasks WHERE state IN ('queued', 'running')").fetchall()
            for task_id, raw in unfinished:
                turn = load_turn(raw)
                task = turn["task"]
                task["state"] = "failed"
                task["events"].append({"kind": "failed", "message": "服务已重启，任务中断。"})
                db.execute("UPDATE tasks SET state = 'failed', turn = ? WHERE id = ?", (dump_turn(turn), task_id))
        if version < SCHEMA_VERSION:
            logger.info("历史数据库已从版本 %s 升级为 %s", version, SCHEMA_VERSION)

    def index_uploads(self, db: sqlite3.Connection, turn: dict):
        task = turn["task"]
        session_id = task["session_id"]
        storage_id = turn.get("upload_id") or task["id"]
        for index, name in enumerate(turn.get("attachments", [])):
            path = stored_attachment(self.path.parent, session_id, storage_id, index, name)
            if path is None:
                continue
            try:
                stats = path.stat()
            except OSError:
                continue
            created_at = task.get("sent_at") or datetime.fromtimestamp(stats.st_mtime, UTC).isoformat()
            db.execute("""
                INSERT INTO uploads (upload_id, session_id, storage_id, file_index, filename, size, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (session_id, storage_id, file_index) DO UPDATE SET deleted_at = NULL
            """, (uuid4().hex, session_id, storage_id, index, name, stats.st_size, created_at))

    def save(self, turn: dict, *, replaces: str | None = None, index_uploads: bool = False,
             context: dict | None = None):
        task = turn["task"]
        with closing(sqlite3.connect(self.path)) as db, db:
            deleted = db.execute(f"""
                DELETE FROM tasks WHERE id = ? RETURNING session_id, {ATTACHMENT_STORAGE}
            """, (replaces,)).fetchone() if replaces else None
            db.execute("""
                INSERT INTO tasks (id, session_id, state, turn) VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET state = excluded.state, turn = excluded.turn
            """, (task["id"], task["session_id"], task["state"], dump_turn(turn)))
            if index_uploads and turn.get("attachments"):
                self.index_uploads(db, turn)
            if deleted:
                mark_orphan(db, *deleted)
            if context is not None:
                db.execute("""
                    INSERT INTO session_context (session_id, context) VALUES (?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET context = excluded.context
                """, (task["session_id"], json.dumps(context, ensure_ascii=False)))

    def remove(self, task_id: str, *, context: dict | None = None):
        with closing(sqlite3.connect(self.path)) as db, db:
            deleted = db.execute(f"""
                DELETE FROM tasks WHERE id = ? RETURNING session_id, {ATTACHMENT_STORAGE}
            """, (task_id,)).fetchone()
            if deleted:
                mark_orphan(db, *deleted)
                session_id = deleted[0]
                if not db.execute("SELECT 1 FROM tasks WHERE session_id = ? LIMIT 1", (session_id,)).fetchone():
                    db.execute("DELETE FROM conversation_settings WHERE session_id = ?", (session_id,))
                    db.execute("DELETE FROM session_context WHERE session_id = ?", (session_id,))
                elif context is not None:
                    db.execute("UPDATE session_context SET context = ? WHERE session_id = ?",
                               (json.dumps(context, ensure_ascii=False), session_id))

    def update_conversation(self, session_id: str, changes: dict) -> bool:
        with closing(sqlite3.connect(self.path)) as db, db:
            result = db.execute("""
                INSERT INTO conversation_settings (session_id, settings)
                SELECT ?, ? WHERE EXISTS (SELECT 1 FROM tasks WHERE session_id = ?)
                ON CONFLICT(session_id) DO UPDATE SET settings = json_patch(settings, excluded.settings)
            """, (session_id, json.dumps(changes, ensure_ascii=False), session_id))
            return result.rowcount == 1

    def delete_conversation(self, session_id: str) -> bool:
        with closing(sqlite3.connect(self.path)) as db, db:
            deleted = db.execute("DELETE FROM tasks WHERE session_id = ?", (session_id,))
            db.execute("DELETE FROM conversation_settings WHERE session_id = ?", (session_id,))
            db.execute("DELETE FROM session_context WHERE session_id = ?", (session_id,))
            db.execute("UPDATE uploads SET deleted_at = ? WHERE session_id = ? AND deleted_at IS NULL",
                       (datetime.now(UTC).isoformat(), session_id))
            return deleted.rowcount > 0

    def restore_context(self, session_id: str) -> dict:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT context FROM session_context WHERE session_id = ?", (session_id,)).fetchone()
        return json.loads(row[0]) if row else {}

    def uploads_page(self, limit: int, offset: int) -> list[sqlite3.Row]:
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return db.execute(READY_UPLOADS + " ORDER BY created_at DESC, upload_id DESC LIMIT ? OFFSET ?",
                              (limit, offset)).fetchall()

    def get_uploads(self, ids: list[str]) -> dict[str, sqlite3.Row]:
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(READY_UPLOADS + " AND upload_id IN (SELECT value FROM json_each(?))",
                              (json.dumps(ids),))
            return {row["upload_id"]: row for row in rows}

    def get_turn(self, task_id: str) -> dict | None:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT turn FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return load_turn(row[0]) if row else None

    def get(self, task_id: str) -> dict | None:
        turn = self.get_turn(task_id)
        return turn["task"] if turn else None

    def daily_usage(self, start: datetime, end: datetime) -> dict[str, int]:
        return history_reads.daily_usage(self.path, start, end)

    def conversations(self, limit: int | None = None, offset: int = 0, *, include_markdown=True,
                      session_id: str | None = None, query: str = "") -> list[dict]:
        return history_reads.conversations(self.path, limit, offset, include_markdown=include_markdown,
                                           session_id=session_id, query=query)
