import json

from markdown_it import MarkdownIt

_MARKDOWN = MarkdownIt("commonmark")
_FIELDS = ("group", "value", "unit", "period", "basis", "definition", "evidence")


def split_report_scope(markdown: str) -> tuple[str, list | None]:
    lines = markdown.splitlines(keepends=True)
    tokens = _MARKDOWN.parse(markdown)
    blocks = [token for token in tokens
              if token.type == "fence" and token.info.strip() == "scope-check" and token.map]
    if not blocks and tokens:
        last = tokens[-1]
        if last.type == "fence" and last.info.strip() in {"json", ""} and last.map:
            try:
                rows = json.loads(last.content)
            except ValueError:
                rows = None
            if isinstance(rows, list) and rows and all(
                isinstance(row, dict) and all(key in row for key in _FIELDS) for row in rows
            ):
                blocks = [last]
    if not blocks:
        return markdown, None
    for block in reversed(blocks):
        start, end = block.map
        del lines[start:end]
    clean = "".join(lines).rstrip()
    if len(blocks) != 1:
        return clean, None
    try:
        rows = json.loads(blocks[0].content)
    except ValueError:
        return clean, None
    return clean, rows if isinstance(rows, list) else None
