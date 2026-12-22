import re
from pathlib import Path

from .documents.attachments import ATTACHMENT_TYPES

UPLOAD_ID = re.compile(r"[0-9a-f]{32}")


def stored_attachment(data_dir: Path, session_id: str, storage_id: str, index: int, name: str) -> Path | None:
    suffix = Path(name).suffix.lower()
    if not UPLOAD_ID.fullmatch(session_id) or not UPLOAD_ID.fullmatch(storage_id) or suffix not in ATTACHMENT_TYPES:
        return None
    relative = Path(session_id, "uploads", storage_id, f"{index}{suffix}")
    path = data_dir / relative
    try:
        if path.resolve() == data_dir.resolve() / relative and path.is_file():
            return path
    except (OSError, RuntimeError):
        pass
    return None
