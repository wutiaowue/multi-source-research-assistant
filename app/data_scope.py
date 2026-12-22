import re

from .evidence import Evidence
from .scope_compare import _UNKNOWN, _basis, _compare, _group_key, _missing, _normalized
from .scope_parse import _FIELDS, split_report_scope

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


def _cell(text: str) -> str:
    return re.sub(r"([\\|`*_\[\]<>])", r"\\\1", " ".join(text.split())) or "未说明"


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
