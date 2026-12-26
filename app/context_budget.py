from .models import ModelConfig

RETAIN_RATIO = 0.16


def estimate_tokens(text: str) -> int:
    ascii_chars = sum(char.isascii() for char in text)
    return len(text) - ascii_chars + (ascii_chars + 3) // 4 + 4


def retain_budget(cfg: ModelConfig) -> int:
    return max(0, int(cfg.context_window * RETAIN_RATIO))


def compacted_after_turn(task: dict) -> bool:
    return any(event.get("kind") == "compact" and event.get("after_turn") and "baseline_tokens" in event
               for event in task.get("events", ()))


def compaction_start(turns: list[dict], compacted_at: str | None) -> int:
    for index, turn in enumerate(turns):
        if turn["task"]["id"] == compacted_at:
            return index + compacted_after_turn(turn["task"])
    return 0


def session_tokens(turns: list[dict]) -> int:
    """Sum billed usage since the latest reset, without counting a turn compacted after its report."""
    used = 0
    for turn in turns:
        task = turn["task"]
        if compacted_after_turn(task):
            used = 0
            continue
        usage = task.get("usage") or {}
        total = (usage.get("input_tokens") or 0) + (usage.get("output_tokens") or 0)
        resets = [event for event in task.get("events", ()) if event.get("kind") == "compact"
                  and not event.get("after_turn")]
        if resets:
            used = 0
            reset = next((event for event in reversed(resets) if "baseline_tokens" in event), {})
            total = max(0, total - reset.get("usage_before_reset", 0))
        used += total
    return used


def resolve_threshold(cfg: ModelConfig) -> int:
    return cfg.compact_threshold or cfg.context_window * 4 // 5
