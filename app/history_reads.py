import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .history_schema import load_turn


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


def daily_usage(path: Path, start: datetime, end: datetime) -> dict[str, int]:
    with closing(sqlite3.connect(path)) as db:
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

def conversations(path: Path, limit: int | None = None, offset: int = 0, *, include_markdown=True,
                  session_id: str | None = None, query: str = "") -> list[dict]:
    with closing(sqlite3.connect(path)) as db:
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
        turn = load_turn(raw)
        task = turn["task"]
        if task["state"] == "running" and any("baseline_tokens" in event for event in task.get("events", ())):
            # This saved frame predates the research request. Its usage is retained for daily accounting.
            task.pop("usage", None)
        conversations[session_id]["turns"].append(turn)
    for item in conversations.values():
        item["turns"].reverse()
    return list(conversations.values())
