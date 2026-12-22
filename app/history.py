import json
import logging
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from .evidence import web_url

logger = logging.getLogger(__name__)
SCHEMA_VERSION = 2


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
    return json.dumps({**turn, "v": SCHEMA_VERSION}, ensure_ascii=False)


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
        db.execute("PRAGMA user_version = 2")
    return version


class TaskHistory:
    def __init__(self, path: Path):
        self.path = path

    def start(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("BEGIN IMMEDIATE")
            version = migrate_schema(db)
            unfinished = db.execute("SELECT id, turn FROM tasks WHERE state IN ('queued', 'running')").fetchall()
            for task_id, raw in unfinished:
                turn = load_turn(raw)
                task = turn["task"]
                task["state"] = "failed"
                task["events"].append({"kind": "failed", "message": "服务已重启，任务中断。"})
                db.execute("UPDATE tasks SET state = 'failed', turn = ? WHERE id = ?", (dump_turn(turn), task_id))
        if version < SCHEMA_VERSION:
            logger.info("历史数据库已从版本 %s 升级为 %s", version, SCHEMA_VERSION)

    def save(self, turn: dict, *, replaces: str | None = None):
        task = turn["task"]
        with closing(sqlite3.connect(self.path)) as db, db:
            if replaces:
                db.execute("DELETE FROM tasks WHERE id = ?", (replaces,))
            db.execute("""
                INSERT INTO tasks (id, session_id, state, turn) VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET state = excluded.state, turn = excluded.turn
            """, (task["id"], task["session_id"], task["state"], dump_turn(turn)))

    def remove(self, task_id: str):
        with closing(sqlite3.connect(self.path)) as db, db:
            deleted = db.execute("DELETE FROM tasks WHERE id = ? RETURNING session_id", (task_id,)).fetchone()
            if deleted:
                db.execute("""
                    DELETE FROM conversation_settings WHERE session_id = ?
                    AND NOT EXISTS (SELECT 1 FROM tasks WHERE session_id = ?)
                """, (deleted[0], deleted[0]))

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
            return deleted.rowcount > 0

    def get_turn(self, task_id: str) -> dict | None:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT turn FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return load_turn(row[0]) if row else None

    def get(self, task_id: str) -> dict | None:
        turn = self.get_turn(task_id)
        return turn["task"] if turn else None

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
