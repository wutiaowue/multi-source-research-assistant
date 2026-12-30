import json
import sqlite3
from datetime import UTC, datetime
from urllib.parse import urlsplit, urlunsplit

from .evidence import web_url

SCHEMA_VERSION = 4
TURN_VERSION = 2

# Edited turns can refer to the attachment directory created by the original task.
ATTACHMENT_STORAGE = "COALESCE(NULLIF(json_extract(turn, '$.upload_id'), ''), id)"


def load_turn(raw: str) -> dict:
    turn = json.loads(raw)
    version = turn.pop("v", 1)
    if version == 1:
        turn.setdefault("attachments", [])
    task = turn["task"]
    if "revision" not in task and "events" in task:
        events = []
        for event in task["events"]:
            kind = event.get("kind")
            if kind in {"think", "finding"} or event.get("tool") == "task":
                continue
            if kind == "file":
                event["message"] = "附件读取"
            events.append({key: value for key, value in event.items() if key not in {"args", "filename", "progress"}})
        task["events"] = events
    prefix = f"/api/evidence/{task['session_id']}/"
    for item in (task.get("evidence") or {}).values():
        url = item.get("url", "")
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
