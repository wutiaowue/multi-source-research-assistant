import json
import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from .evidence import web_url
from .uploads import stored_attachment

logger = logging.getLogger(__name__)
SCHEMA_VERSION = 4
TURN_VERSION = 2

# Edited turns can refer to the attachment directory created by the original task.
ATTACHMENT_STORAGE = "COALESCE(NULLIF(json_extract(turn, '$.upload_id'), ''), id)"
READY_UPLOADS = f"""
    SELECT uploads.* FROM uploads
    WHERE deleted_at IS NULL AND EXISTS (
        SELECT 1 FROM tasks WHERE tasks.session_id = uploads.session_id
        AND {ATTACHMENT_STORAGE} = uploads.storage_id AND state IN ('completed', 'cancelled', 'failed')
    )
"""


def load_turn(raw: str) -> dict:
    turn = json.loads(raw)
    version = turn.pop("v", 1)
    if version == 1:
        turn.setdefault("attachments", [])
    task = turn["task"]
    prefix = f"/api/evidence/{task['session_id']}/"
    for item in (task.get("evidence") or {}).values():
        url = item["url"]
        if not web_url(url):
            continue
        parts = urlsplit(url)
        if parts.path.startswith(prefix):
            relative = urlunsplit(("", "", parts.path, parts.query, parts.fragment))
            item["url"] = relative
            task["markdown"] = task.get("markdown", "").replace(f"](<{url}>)", f"](<{relative}>)")
    return turn


def dump_turn(turn: dict) -> str:
    return json.dumps({**turn, "v": TURN_VERSION}, ensure_ascii=False)


def utc_timestamp(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        sent = datetime.fromisoformat(value)
        if sent.tzinfo is None:
            return None
        return sent.astimezone(UTC).isoformat(timespec="microseconds")
    except (ValueError, OverflowError):
        return None


def search_excerpt(title: str | None, question: str, markdown: str, term: str) -> str | None:
    if title and term in title.lower():
        return ""
    for label, text in (("提问", question), ("研报", markdown)):
        index = text.lower().find(term)
        if index >= 0:
            start = max(0, index - 8)
            end = index + min(len(term), 36) + 32
            excerpt = " ".join(text[start:end].split())
            return f"{label} · {'…' if start else ''}{excerpt}{'…' if end < len(text) else ''}"
    return None


def migrate_schema(db: sqlite3.Connection) -> int:
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        raise RuntimeError(f"历史数据库版本 {version} 高于当前支持的版本 {SCHEMA_VERSION}")
    if version < 1:
        db.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                position INTEGER PRIMARY KEY,
                id TEXT NOT NULL UNIQUE,
                session_id TEXT NOT NULL,
                state TEXT NOT NULL,
                turn TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS conversation_settings (
                session_id TEXT PRIMARY KEY,
                settings TEXT NOT NULL
            )
        """)
    if version < 2:
        db.execute("CREATE INDEX IF NOT EXISTS tasks_session ON tasks(session_id, position)")
    if version < 3:
        db.execute("""
            CREATE TABLE uploads (
                upload_id TEXT PRIMARY KEY NOT NULL,
                session_id TEXT NOT NULL,
                storage_id TEXT NOT NULL,
                file_index INTEGER NOT NULL,
                filename TEXT NOT NULL,
                size INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                deleted_at TEXT,
                UNIQUE (session_id, storage_id, file_index)
            )
        """)
        db.execute("CREATE INDEX uploads_recent ON uploads(created_at DESC, upload_id DESC) WHERE deleted_at IS NULL")
        db.execute(f"CREATE INDEX tasks_attachment_storage ON tasks({ATTACHMENT_STORAGE}, session_id)")
    if version < 4:
        db.execute("""
            CREATE TABLE IF NOT EXISTS session_context (
                session_id TEXT PRIMARY KEY,
                context TEXT NOT NULL
            )
        """)
        db.execute("PRAGMA user_version = 4")
    return version


def mark_orphan(db: sqlite3.Connection, session_id: str, storage_id: str):
    db.execute(f"""
        UPDATE uploads SET deleted_at = ? WHERE session_id = ? AND storage_id = ? AND deleted_at IS NULL
        AND NOT EXISTS (SELECT 1 FROM tasks WHERE session_id = uploads.session_id AND
                        {ATTACHMENT_STORAGE} = uploads.storage_id)
    """, (datetime.now(UTC).isoformat(), session_id, storage_id))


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

    def remove(self, task_id: str):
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
        with closing(sqlite3.connect(self.path)) as db:
            db.create_function("utc_timestamp", 1, utc_timestamp, deterministic=True)
            input_tokens, output_tokens, measured, missing = db.execute("""
                WITH today AS (
                    SELECT json_extract(turn, '$.task.usage.input_tokens') AS input,
                           json_extract(turn, '$.task.usage.output_tokens') AS output,
                           json_type(turn, '$.task.usage.input_tokens') AS input_type,
                           json_type(turn, '$.task.usage.output_tokens') AS output_type
                    FROM tasks
                    WHERE utc_timestamp(json_extract(turn, '$.task.sent_at')) >= :start
                    AND utc_timestamp(json_extract(turn, '$.task.sent_at')) < :end
                ), measured AS (
                    SELECT input, output, input_type = 'integer' AND output_type = 'integer'
                        AND input >= 0 AND output >= 0 AS valid FROM today
                )
                SELECT COALESCE(SUM(CASE WHEN valid THEN input END), 0),
                       COALESCE(SUM(CASE WHEN valid THEN output END), 0),
                       COUNT(CASE WHEN valid THEN 1 END), COUNT(*) - COUNT(CASE WHEN valid THEN 1 END)
                FROM measured
            """, {"start": utc_timestamp(start.isoformat()), "end": utc_timestamp(end.isoformat())}).fetchone()
        return {"input_tokens": input_tokens, "output_tokens": output_tokens,
                "measured_tasks": measured, "missing_tasks": missing}

    def conversations(self, limit: int | None = None, offset: int = 0, *, include_markdown=True,
                      session_id: str | None = None, query: str = "") -> list[dict]:
        with closing(sqlite3.connect(self.path)) as db:
            db.create_function("search_excerpt", 4, search_excerpt, deterministic=True)
            rows = db.execute("""
                WITH matches AS MATERIALIZED (
                    SELECT session_id, position,
                        search_excerpt(json_extract(settings, '$.title'), json_extract(turn, '$.question'),
                            COALESCE(json_extract(turn, '$.task.markdown'), ''), :query) AS excerpt
                    FROM tasks LEFT JOIN conversation_settings USING (session_id)
                    WHERE :query <> ''
                )
                SELECT session_id,
                    CASE WHEN :include_markdown THEN turn ELSE
                        json_set(turn, '$.task.markdown', '', '$.task.evidence', json('{}'))
                    END,
                    settings,
                    (SELECT excerpt FROM matches WHERE matches.session_id = tasks.session_id AND excerpt IS NOT NULL
                        ORDER BY position LIMIT 1)
                FROM tasks
                LEFT JOIN conversation_settings USING (session_id)
                WHERE (:session_id IS NULL OR session_id = :session_id)
                AND (:unpaged OR session_id IN (
                    SELECT session_id FROM tasks
                    WHERE :query = '' OR session_id IN (SELECT session_id FROM matches WHERE excerpt IS NOT NULL)
                    GROUP BY session_id
                    ORDER BY MAX(position) DESC LIMIT :limit OFFSET :offset
                ))
                ORDER BY position DESC
            """, {"unpaged": limit is None and offset == 0 and not query, "limit": limit or -1, "offset": offset,
                  "include_markdown": include_markdown, "session_id": session_id, "query": query.lower()}).fetchall()
        conversations = {}
        for session_id, raw, settings, excerpt in rows:
            if session_id not in conversations:
                conversations[session_id] = {"id": session_id, "turns": [], **json.loads(settings or "{}")}
                if excerpt is not None:
                    conversations[session_id]["search_excerpt"] = excerpt
            conversations[session_id]["turns"].append(load_turn(raw))
        for item in conversations.values():
            item["turns"].reverse()
        return list(conversations.values())
