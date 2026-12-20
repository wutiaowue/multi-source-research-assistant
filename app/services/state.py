import asyncio
from dataclasses import dataclass, field
from pathlib import Path

from ..evidence import Evidence

FINAL_STATES = {"completed", "cancelled", "failed"}
REPORT_FILES = {"report.md", "report.pdf"}


@dataclass
class Session:
    id: str
    files: dict[str, Path] = field(default_factory=dict)
    current: str | None = None
    evidence: Evidence = field(default_factory=Evidence)


@dataclass
class ResearchTask:
    id: str
    session_id: str
    state: str = "queued"
    events: list[dict] = field(default_factory=list)
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    worker: asyncio.Task | None = None
    markdown: str = ""
    question: str = ""
    attachments: list[str] = field(default_factory=list)
    evidence: dict[str, dict[str, str]] = field(default_factory=dict)

    def publish(self, kind: str, message: str):
        self.events.append({"kind": kind, "message": message})
        self.changed.set()

    def settle(self, state: str, message: str):
        if self.state not in FINAL_STATES:
            self.state = state
            self.publish(state, message)

    def snapshot(self):
        return {
            "id": self.id, "session_id": self.session_id, "state": self.state, "events": self.events,
            "markdown": self.markdown, "files": sorted(REPORT_FILES) if self.state == "completed" else [],
            "evidence": self.evidence,
        }

    def turn(self):
        return {
            "question": self.question, "attachments": self.attachments, "task": self.snapshot(),
        }
