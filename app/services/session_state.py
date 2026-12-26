from dataclasses import dataclass
from pathlib import Path

from ..context_budget import compaction_start
from ..evidence import Evidence
from ..history import TaskHistory
from ..uploads import stored_attachment
from .state import Session

IDLE_SESSION_SECONDS = 24 * 60 * 60
SESSION_SWEEP_SECONDS = 10 * 60
LEGACY_CONTEXT_TURNS = 6
LEGACY_CONTEXT_CHARS = 2_000


@dataclass
class RecalledFiles:
    session_id: str
    expires_at: float
    files: dict[str, Path]


def session_context(session: Session) -> dict:
    evidence = session.evidence
    return {"checkpoint_id": session.checkpoint_id, "entries": evidence.entries,
            "materials": evidence.materials, "excerpts": evidence.excerpts,
            "compact_summary": session.compact_summary, "compacted_at": session.compacted_at,
            "compact_tail": session.compact_tail}


def compact_messages(summary: str) -> list[dict[str, str]]:
    return [{"role": "user", "content": "【此前会话已压缩，摘要如下】\n" + summary},
            {"role": "assistant", "content": "已了解前情，继续回答。"}]


def legacy_pair(turn: dict) -> tuple[str, str]:
    report = turn["task"].get("markdown") or turn["task"].get("chat_reply", "")
    return turn["question"][:LEGACY_CONTEXT_CHARS], report[:LEGACY_CONTEXT_CHARS]


def legacy_messages(summary: str, tail: list[tuple[str, str]]) -> list[dict[str, str]]:
    messages = compact_messages(summary) if summary else []
    for question, report in tail:
        messages.extend(({"role": "user", "content": question[:LEGACY_CONTEXT_CHARS]},
                         {"role": "assistant", "content": report[:LEGACY_CONTEXT_CHARS]}))
    return messages


def restore_session(history: TaskHistory, data_dir: Path, session_id: str) -> Session | None:
    conversations = history.conversations(session_id=session_id, include_markdown=False)
    if not conversations:
        return None
    turns = conversations[0]["turns"]
    context = history.restore_context(session_id)
    evidence = Evidence()
    evidence.entries = {key: (url, label) for key, (url, label) in context.get("entries", {}).items()}
    evidence.ids = {url: key for key, (url, _) in evidence.entries.items()}
    evidence.materials = context.get("materials", {})
    evidence.excerpts = context.get("excerpts", {})
    evidence.material_ids = {
        (label, evidence.excerpts[key][0]): key for key, label in evidence.materials.items()
    }
    session = Session(session_id, current=turns[-1]["task"]["id"], evidence=evidence,
                      checkpoint_id=context.get("checkpoint_id"), compact_summary=context.get("compact_summary", ""),
                      compacted_at=context.get("compacted_at"), compact_tail=context.get("compact_tail", []))
    for turn in turns:
        storage_id = turn.get("upload_id") or turn["task"]["id"]
        for index, name in enumerate(turn["attachments"]):
            path = stored_attachment(data_dir, session_id, storage_id, index, name)
            if path is None:
                session.files.pop(name, None)
            else:
                session.files[name] = path
    if not session.checkpoint_id:
        start = compaction_start(turns, session.compacted_at)
        task_ids = [turn["task"]["id"] for turn in turns[start:] if turn["task"]["state"] == "completed"]
        compacted = bool(session.compact_summary or session.compact_tail)
        if compacted:
            task_ids = list(dict.fromkeys([*session.compact_tail, *task_ids]))
        else:
            task_ids = task_ids[-LEGACY_CONTEXT_TURNS:]
        tail = []
        for task_id in reversed(task_ids):
            turn = history.get_turn(task_id)
            if turn and (compacted or (turn["question"] and turn["task"].get("markdown"))):
                tail.append(legacy_pair(turn))
            if len(tail) == LEGACY_CONTEXT_TURNS:
                break
        session.legacy_messages = legacy_messages(session.compact_summary, tail[::-1])
    return session
