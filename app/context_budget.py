from .models import ModelConfig

RETAIN_RATIO = 0.16


def estimate_tokens(text: str) -> int:
    ascii_chars = sum(char.isascii() for char in text)
    return len(text) - ascii_chars + (ascii_chars + 3) // 4 + 4


def retain_budget(cfg: ModelConfig) -> int:
    return max(0, int(cfg.context_window * RETAIN_RATIO))


def session_tokens(turns: list[dict]) -> int:
    """Sum chronological input/output usage, including the turn that starts each new cycle."""
    used = 0
    for turn in turns:
        task = turn["task"]
        if any(event.get("kind") == "compact" for event in task.get("events", ())):
            used = 0
        usage = task.get("usage") or {}
        used += (usage.get("input_tokens") or 0) + (usage.get("output_tokens") or 0)
    return used


def resolve_threshold(cfg: ModelConfig) -> int:
    return cfg.compact_threshold or cfg.context_window * 4 // 5
