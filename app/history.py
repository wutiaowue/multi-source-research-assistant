import json
import sqlite3
from contextlib import closing
from pathlib import Path


class TaskHistory:
    def __init__(self, path: Path):
        self.path = path

    def start(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    position INTEGER PRIMARY KEY,
                    id TEXT NOT NULL UNIQUE,
                    session_id TEXT NOT NULL,
                    state TEXT NOT NULL,
                    turn TEXT NOT NULL
                )
            """)
            unfinished = db.execute("SELECT id, turn FROM tasks WHERE state IN ('queued', 'running')").fetchall()
            for task_id, raw in unfinished:
                turn = json.loads(raw)
                task = turn["task"]
                task["state"] = "failed"
                task["events"].append({"kind": "failed", "message": "服务已重启，任务中断。"})
                db.execute("UPDATE tasks SET state = 'failed', turn = ? WHERE id = ?", (json.dumps(turn), task_id))

    def save(self, turn: dict, *, replaces: str | None = None):
        task = turn["task"]
        with closing(sqlite3.connect(self.path)) as db, db:
            if replaces:
                db.execute("DELETE FROM tasks WHERE id = ?", (replaces,))
            db.execute("""
                INSERT INTO tasks (id, session_id, state, turn) VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET state = excluded.state, turn = excluded.turn
            """, (task["id"], task["session_id"], task["state"], json.dumps(turn, ensure_ascii=False)))

    def remove(self, task_id: str):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))

    def get_turn(self, task_id: str) -> dict | None:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT turn FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def get(self, task_id: str) -> dict | None:
        turn = self.get_turn(task_id)
        return turn["task"] if turn else None

    def conversations(self) -> list[dict]:
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT session_id, turn FROM tasks ORDER BY position DESC").fetchall()
        conversations: dict[str, list[dict]] = {}
        for session_id, raw in rows:
            conversations.setdefault(session_id, []).append(json.loads(raw))
        return [{"id": session_id, "turns": turns[::-1]} for session_id, turns in conversations.items()]
