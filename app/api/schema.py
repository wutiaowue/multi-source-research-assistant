from typing import Literal, NotRequired, TypedDict

from ..services.state import ReplyStyle


class TaskEventResponse(TypedDict):
    kind: str
    message: str
    phase: NotRequired[Literal["parsing", "done", "failed"]]
    tool: NotRequired[str]
    step_id: NotRequired[int]
    sources_count: NotRequired[int]
    source_url: NotRequired[str]
    duration_ms: NotRequired[int]
    at: NotRequired[str]
    summary_chars: NotRequired[int]
    summary_tokens: NotRequired[int]
    tail_turns: NotRequired[int]
    tail_tokens: NotRequired[int]
    baseline_tokens: NotRequired[int]
    after_turn: NotRequired[bool]
    usage_before_reset: NotRequired[int]


class EvidenceResponse(TypedDict):
    url: NotRequired[str]
    label: str
    excerpt: NotRequired[str]


class TokenUsageResponse(TypedDict):
    input_tokens: int
    output_tokens: int


class ResearchTaskResponse(TypedDict):
    id: str
    session_id: str
    state: Literal["queued", "running", "completed", "cancelled", "failed"]
    events: list[TaskEventResponse]
    mode: NotRequired[Literal["answer", "research"]]
    revision: NotRequired[int]
    notice: NotRequired[str]
    markdown: str
    chat_reply: NotRequired[str]
    reply_points: NotRequired[list[str]]
    reply_caveat: NotRequired[str]
    reply_follow_ups: NotRequired[list[str]]
    reply_style: NotRequired[ReplyStyle]
    model: NotRequired[str]
    draft: NotRequired[str]
    files: list[str]
    sent_at: NotRequired[str]
    markdown_normalized: NotRequired[bool]
    evidence: NotRequired[dict[str, EvidenceResponse]]
    usage: NotRequired[TokenUsageResponse]


class ModelResponse(TypedDict):
    id: str
    label: str
    model: str
    provider: str
    base_url: str
    context_window: int
    max_output: int
    compact_threshold: int
    supports_thinking: bool
    builtin: bool
    has_key: bool


class ModelListResponse(TypedDict):
    default: str
    models: list[ModelResponse]


class ModelDiscoveryItem(TypedDict):
    id: str
    context_window: NotRequired[int]
    max_output: NotRequired[int]


class ModelDiscoveryResponse(TypedDict):
    models: list[ModelDiscoveryItem]


class ActiveTaskResponse(TypedDict):
    id: str
    session_id: str
    state: Literal["queued", "running"]
    sent_at: str
    question: str


class TaskQueueResponse(TypedDict):
    tasks: list[ActiveTaskResponse]


class TurnResponse(TypedDict):
    question: str
    attachments: list[str]
    task: ResearchTaskResponse
    timeRange: NotRequired[str]
    upload_id: NotRequired[str]


class ConversationResponse(TypedDict):
    id: str
    turns: list[TurnResponse]
    title: NotRequired[str]
    group: NotRequired[str | None]
    pinned: NotRequired[bool]
    archived: NotRequired[bool]
    search_excerpt: NotRequired[str]


class HistoryResponse(TypedDict):
    conversations: list[ConversationResponse]
    next_offset: int | None


class UploadResponse(TypedDict):
    upload_id: str
    session_id: str
    name: str
    size: int
    created_at: str


class UploadCatalogResponse(TypedDict):
    uploads: list[UploadResponse]
    next_offset: int | None
