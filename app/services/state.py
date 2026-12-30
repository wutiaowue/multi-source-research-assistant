import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import Literal, get_args

from ..evidence import Evidence
from ..models import BUILTIN_MODEL, ModelConfig

FINAL_STATES = {"completed", "cancelled", "failed"}
REPORT_FILES = {"report.md", "report.pdf"}
ReplyStyle = Literal["warm", "concise", "professional", "friendly", "calm"]
DEFAULT_REPLY_STYLE: ReplyStyle = "warm"
REPLY_STYLES = frozenset(get_args(ReplyStyle))


@dataclass
class Session:
    id: str
    files: dict[str, Path] = field(default_factory=dict)
    current: str | None = None
    evidence: Evidence = field(default_factory=Evidence)
    checkpoint_id: str | None = None
    changing: bool = False
    touched_at: float = field(default_factory=monotonic)
    legacy_messages: list[dict[str, str]] = field(default_factory=list)
    compact_summary: str = ""
    compacted_at: str | None = None
    compact_tail: list[str] = field(default_factory=list)


@dataclass
class ResearchTask:
    id: str
    session_id: str
    state: str = "queued"
    events: list[dict] = field(default_factory=list)
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    worker: asyncio.Task | None = None
    markdown: str = ""
    draft: str = ""
    mode: Literal["answer", "research"] | None = None
    revision: int = 0
    notice: str = ""
    chat_reply: str = ""
    reply_points: list[str] = field(default_factory=list)
    reply_caveat: str = ""
    reply_follow_ups: list[str] = field(default_factory=list)
    reply_style: str = DEFAULT_REPLY_STYLE
    model: str = BUILTIN_MODEL
    model_config: ModelConfig | None = field(default=None, repr=False)
    markdown_normalized: bool = False
    question: str = ""
    attachments: list[str] = field(default_factory=list)
    sent_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    upload_id: str | None = None
    before: Session | None = None
    edited: bool = False
    evidence: dict[str, dict[str, str]] = field(default_factory=dict)
    usage: dict[str, int] = field(default_factory=dict)
    web_queries: int = 0
    web_reads: int = 0
    web_deadline: float = float("inf")
    compacting: bool = False
    waiting_for_usage: bool = False
    history_context_tokens: int = 0
    context_usage_offset: int = 0
    model_usage_ids: set[str] = field(default_factory=set)
    root_compaction_pending: bool = False
    compaction_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    @property
    def total_usage(self) -> int:
        return sum(self.usage.values())

    def add_model_usage(self, message_id: str | None, usage):
        if message_id in self.model_usage_ids:
            return
        if message_id:
            self.model_usage_ids.add(message_id)
        self.add_usage(usage)
        if usage["input_tokens"] + usage["output_tokens"] > 0:
            self.refresh()

    def add_usage(self, usage, *, summary: bool = False):
        for key in ("input_tokens", "output_tokens"):
            self.usage[key] = self.usage.get(key, 0) + usage[key]
        if self.waiting_for_usage and not summary and usage["input_tokens"] + usage["output_tokens"] > 0:
            self.waiting_for_usage = False
            self.refresh()

    def refresh(self, *, notify: bool = True):
        self.revision += 1
        if notify:
            self.changed.set()

    def publish(self, kind: str, message: str, **details: str | int):
        if self.state not in FINAL_STATES or kind == self.state:
            self.events.append({"kind": kind, "message": message, "at": datetime.now(UTC).isoformat(), **details})
            self.refresh()

    def start_source(self, tool: str, message: str) -> int:
        self.mode = "research"
        step_id = len(self.events)
        self.publish("tool", message, tool=tool, step_id=step_id)
        return step_id

    def settle(self, state: str, message: str):
        if self.state not in FINAL_STATES:
            self.draft = ""
            self.state = state
            self.publish(state, message)

    def reply_extras_snapshot(self):
        return {key: value for key, value in (
            ("reply_points", self.reply_points),
            ("reply_caveat", self.reply_caveat),
            ("reply_follow_ups", self.reply_follow_ups),
        ) if value}

    def snapshot(self, *, include_draft: bool = True):
        usage = {} if self.state == "running" and self.waiting_for_usage else self.usage
        return {
            "id": self.id, "session_id": self.session_id, "state": self.state, "events": list(self.events),
            "revision": self.revision,
            **({"mode": self.mode} if self.mode else {}),
            **({"notice": self.notice} if self.notice else {}),
            "markdown": self.markdown if self.state == "completed" else "",
            "files": sorted(REPORT_FILES) if self.state == "completed" and self.mode != "answer" else [],
            "evidence": self.evidence, "sent_at": self.sent_at,
            **({"usage": usage} if usage else {}),
            "reply_style": self.reply_style,
            "model": self.model,
            **({"chat_reply": self.chat_reply} if self.chat_reply and self.state == "completed" else {}),
            **(self.reply_extras_snapshot() if self.state == "completed" else {}),
            **({"draft": self.draft} if include_draft and self.state == "running" and self.draft else {}),
            **({"markdown_normalized": True} if self.markdown_normalized else {}),
        }

    def turn(self):
        snapshot = self.snapshot(include_draft=False)
        # Persist every measured call, including summary and superseded attempts.
        if self.usage:
            snapshot["usage"] = self.usage
        return {
            "question": self.question, "attachments": self.attachments, "task": snapshot,
            **({"upload_id": self.upload_id} if self.upload_id else {}),
        }
