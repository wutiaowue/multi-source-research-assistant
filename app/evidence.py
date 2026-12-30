import re
from contextvars import ContextVar
from pathlib import Path
from urllib.parse import urlencode, urlsplit

current_evidence: ContextVar["Evidence"] = ContextVar("current_evidence")
_CITATION = re.compile(r"\[\[([EM][0-9]+)\]\]")


def web_url(value: str) -> bool:
    if not value or re.search(r"[\s\x00-\x1f\x7f<>\\]", value):
        return False
    try:
        parts = urlsplit(value)
        return parts.scheme in {"http", "https"} and bool(parts.hostname) and parts.username is None
    except ValueError:
        return False


class Evidence:
    def __init__(self):
        self.entries: dict[str, tuple[str, str]] = {}
        self.ids: dict[str, str] = {}
        self.materials: dict[str, str] = {}
        self.material_ids: dict[tuple[str, str], str] = {}
        self.excerpts: dict[str, list[str]] = {}

    def add(self, url: str, label: str, excerpt: str = "", *, primary: bool = False) -> str:
        key = self.ids.get(url)
        if key is None:
            key = f"E{len(self.entries) + 1}"
            self.entries[key] = (url, label)
            self.ids[url] = key
        samples = self.excerpts.setdefault(key, [])
        if primary and excerpt:
            self.entries[key] = (url, label)
            if excerpt in samples:
                samples.remove(excerpt)
            samples.insert(0, excerpt)
        elif excerpt and excerpt not in samples:
            samples.append(excerpt)
        return f"[[{key}]]"

    def add_material(self, label: str, excerpt: str) -> str:
        material = (label, excerpt)
        key = self.material_ids.get(material)
        if key is None:
            key = f"M{len(self.materials) + 1}"
            self.material_ids[material] = key
            self.materials[key] = label
            self.excerpts[key] = [excerpt]
        return f"[[{key}]]"

    def resolve(self, markdown: str, *, include_materials: bool = False) -> tuple[str, dict[str, dict[str, str]]]:
        index: dict[str, dict[str, str]] = {}

        def replace(match: re.Match) -> str:
            key = match[1]
            if key in self.materials:
                material = self.materials[key]
                label = re.sub(r"([\\|`*_\[\]<>])", r"\\\1", material)
                if include_materials:
                    index[key] = {"label": material, "excerpt": self.excerpts[key][0][:400]}
                    return f"（证据 {key} · {label}）"
                return f"（{label}）"
            if key not in self.entries:
                return "（证据未核实）"
            url, label = self.entries[key]
            index[key] = {"url": url, "label": label}
            if samples := self.excerpts.get(key):
                index[key]["excerpt"] = samples[0][:400]
            return f"[证据 {key[1:]} · {label}](<{url}>)"

        return _CITATION.sub(replace, markdown), index


def cite_attachment(path: Path, *, page: int = 0, sheet: str = "", row: int = 0, excerpt: str = "") -> str:
    session_id, _, upload_id, filename = path.parts[-4:]
    url = f"/api/evidence/{session_id}/{upload_id}/{filename}"
    if page:
        return current_evidence.get().add(f"{url}#page={page}", f"PDF 第 {page} 页", excerpt)
    query = urlencode({"sheet": sheet, "row": row})
    return current_evidence.get().add(f"{url}?{query}", f"Excel 第 {row} 行", excerpt)
