import json
import re
import unicodedata
from decimal import Decimal

from markdown_it import MarkdownIt

from .evidence import Evidence

_MARKDOWN = MarkdownIt("commonmark")
_FIELDS = ("group", "value", "unit", "period", "basis", "definition", "evidence")
_UNKNOWN = {"", "未知", "未说明", "未披露", "待核实", "不详", "—"}
_NUMBER = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")
_SCALE_SEPARATOR = re.compile(r"(?<=[0-9]),(?=[0-9]{3}(?:[,.]|[^0-9]|$))")
_DATE = re.compile(r"([0-9]{4})(?:年|-)([0-9]{1,2})(?:月(?:([0-9]{1,2})日)?|(?:-([0-9]{1,2}))?(?![0-9]))")
_BASIS_ALIASES = {
    "全球交付量": ("全球交付量", "全球交付"),
    "国内零售量": ("国内零售量", "国内零售", "中国境内零售"),
}
_GENERIC_DEFINITIONS = {
    "全球交付量": "通常指全球各市场向客户交付的车辆数，具体规则以披露方为准",
    "国内零售量": "通常指国内市场的终端零售车辆数，具体范围以统计机构为准",
}
SCOPE_INSTRUCTIONS = (
    "\n报告末尾必须追加一个 JSON 数组代码块（最多 24 项）。代码块第一行为 ```scope-check，最后一行为 ```。"
    "每个关键数字对应一项，键和值均用双引号，结构为："
    '{"group":"同一主体与待比较的指标族","value":"仅原始数值","unit":"原始单位",'
    '"period":"数据覆盖时间","basis":"统计口径","definition":"来源披露的原句定义","evidence":"E1"}。'
    "evidence 只填写该项对应的已返回编号 E1 或 M1 等，不加方括号，缺项填空字符串。"
    "数值保留原始单位与数量级，时间用完整年月或日期，勿把发布日期写成统计时间。"
    "披露定义时尽量逐字提取，未披露则留空。属于同一主体同类销量的数字归入同一 group，"
    "例如甲车企的全球交付量和国内零售量都用 group=甲车企销量，basis 分别只写全球交付量、国内零售量；"
    "时间、单位和统计口径只填各自字段，勿填进 group。"
    "采用的数字和用来解释冲突或证据不足的候选数字都应列出。"
    "在正文中对不一致的时间、单位或口径并列说明，避免直接相减、求占比或合并；"
    "同口径但数字冲突时保留双方值并说明待核实。没有关键数字时输出空数组。"
    "只提供结构化代码块，正文勿另加同名的数据口径检查章节。\n"
)


def _normalized(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def _period(text: str) -> str:
    def replace(match: re.Match) -> str:
        year, month, day_cn, day_iso = match.groups()
        day = day_cn or day_iso
        return f"{year}-{int(month):02d}" + (f"-{int(day):02d}" if day else "")
    return _DATE.sub(replace, text)


def _cell(text: str) -> str:
    return re.sub(r"([\\|`*_\[\]<>])", r"\\\1", " ".join(text.split())) or "未说明"


def _basis(text: str) -> str:
    value = _normalized(text)
    return next((key for key, aliases in _BASIS_ALIASES.items() if value in aliases), value)


def _group_key(row: dict[str, str]) -> str:
    group = _period(_normalized(row["group"]))
    basis = _basis(row["basis"].split("（", 1)[0].split("(", 1)[0])
    if basis in _BASIS_ALIASES:
        for alias in _BASIS_ALIASES[basis]:
            if group.endswith(alias):
                group = group.removesuffix(alias) + "销量"
                break
    period = _period(_normalized(row["period"]))
    if period not in _UNKNOWN:
        group = re.sub(rf"(?<![\d-]){re.escape(period)}(?![\d-])", "", group, count=1)
    return group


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


def _missing(row: dict[str, str], excerpts: list[str]) -> list[str]:
    if not excerpts:
        return ["缺少可核对的来源"]
    samples = [_normalized(excerpt) for excerpt in excerpts]
    number = _SCALE_SEPARATOR.sub("", _normalized(row["value"]))
    unit = _normalized(row["unit"])
    period = _period(_normalized(row["period"]))
    basis = _normalized(row["basis"])
    short_basis, _, qualifier = basis.partition("(")
    aliases = _BASIS_ALIASES.get(_basis(short_basis), (short_basis,))
    qualifier = qualifier.removesuffix(")")
    if _NUMBER.fullmatch(number) and unit not in _UNKNOWN:
        escaped_unit = re.escape(unit)
        escaped_number = re.escape(number)
        measurement = re.compile(
            rf"(?<![\d.+-]){escaped_number},?{escaped_unit}(?![a-z0-9])"
            rf"|[(]{escaped_unit}[)]:{escaped_number}(?![\d.])"
        )
    else:
        measurement = None
    gaps = []
    for sample in samples:
        numeric = _SCALE_SEPARATOR.sub("", sample)
        missing = []
        if not measurement or not measurement.search(numeric):
            missing.append("数值或单位")
        if period in _UNKNOWN or not re.search(rf"(?<![\d-]){re.escape(period)}(?![\d-])", _period(sample)):
            missing.append("时间范围")
        definition = _normalized(row["definition"])
        if short_basis in _UNKNOWN or not any(alias in sample for alias in aliases) or (
            qualifier and qualifier not in sample and qualifier not in definition
        ):
            missing.append("统计口径")
        if definition not in _UNKNOWN and definition not in sample:
            missing.append("定义")
        gaps.append(missing)
    return min(gaps, key=len)


def _compare(rows: list[dict[str, str]], has_gaps: bool) -> str:
    if len(rows) < 2:
        return "证据不足，无法交叉比较。" if has_gaps else "目前只有一项有据数据，可按该口径引用。"
    differing = [
        label for key, label, normalize in (
            ("period", "时间范围", lambda value: _period(_normalized(value))),
            ("unit", "单位", _normalized),
            ("basis", "统计口径", _basis),
        )
        if len({normalize(row[key]) for row in rows}) > 1
    ]
    if differing:
        result = "、".join(f"{item}不一致" for item in differing) + "。不可直接比较、合并或用于计算差值。"
    elif len({_normalized(row["definition"]) for row in rows} - _UNKNOWN) > 1:
        result = "统计口径名称相同，但来源定义表述不同。需先核对定义，再决定能否比较。"
    elif len({Decimal(_SCALE_SEPARATOR.sub("", _normalized(row["value"]))) for row in rows}) > 1:
        result = "同一时间、单位和统计口径下存在数值冲突，未选定单一结论。"
    else:
        result = "现有资料的时间、单位、统计口径一致，数值一致。"
    return result + (" 其余数据证据不足。" if has_gaps else "")


def check_report_scope(markdown: str, evidence: Evidence) -> str:
    body, raw_rows = split_report_scope(markdown)
    heading = "\n\n## 数据口径检查\n\n"
    if raw_rows == []:
        return body + heading + "未列出可核对的关键数字，无法判断口径是否一致。"
    if raw_rows is None:
        return body + heading + "证据不足，未取得可比较的关键数字和统计条件。"

    groups: dict[str, list[dict[str, str]]] = {}
    incomplete = len(raw_rows) > 24
    for raw in raw_rows[:24]:
        if not isinstance(raw, dict) or not all(isinstance(raw.get(key), str) for key in _FIELDS):
            incomplete = True
            continue
        row = {key: raw[key].strip()[:240] for key in _FIELDS}
        if _normalized(row["group"]) in _UNKNOWN:
            incomplete = True
            continue
        groups.setdefault(_group_key(row), []).append(row)

    sections = []
    for group_key, rows in groups.items():
        table = [
            "| 关键数字 | 时间范围 | 统计口径 | 定义 | 来源与核对结果 |",
            "| --- | --- | --- | --- | --- |",
        ]
        supported = []
        for row in rows:
            key = row["evidence"]
            missing = _missing(row, evidence.excerpts.get(key, []))
            if not missing:
                supported.append(row)
            note = "证据不足（" + "、".join(missing) + "）" if missing else "来源片段有对应信息"
            citation = f" [[{key}]]" if key in evidence.excerpts else ""
            definition = row["definition"]
            if not evidence.excerpts.get(key) or _normalized(definition) in _UNKNOWN or "定义" in missing:
                definition = _GENERIC_DEFINITIONS.get(_basis(row["basis"]), "")
                if definition:
                    definition = f"来源定义待核实。{definition}。"
            fields = [f"{row['value']} {row['unit']}", row["period"], row["basis"], definition]
            table.append("| " + " | ".join([*map(_cell, fields), note + citation]) + " |")
        group = rows[0]["group"] if len({row["group"] for row in rows}) == 1 else group_key
        comparison = _compare(supported, len(supported) < len(rows))
        sections.append(f"### {_cell(group)}\n\n" + "\n".join(table) + "\n\n" + comparison)
    if incomplete:
        sections.append("部分关键数字缺少完整的核对信息，或超出本次核对上限，按证据不足处理。")
    return body + heading + "\n\n".join(sections)
