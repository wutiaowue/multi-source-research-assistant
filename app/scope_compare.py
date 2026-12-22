import re
import unicodedata
from decimal import Decimal

_UNKNOWN = {"", "未知", "未说明", "未披露", "待核实", "不详", "—"}
_NUMBER = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")
_SCALE_SEPARATOR = re.compile(r"(?<=[0-9]),(?=[0-9]{3}(?:[,.]|[^0-9]|$))")
_DATE = re.compile(r"([0-9]{4})(?:年|-)([0-9]{1,2})(?:月(?:([0-9]{1,2})日)?|(?:-([0-9]{1,2}))?(?![0-9]))")
_BASIS_ALIASES = {
    "全球交付量": ("全球交付量", "全球交付"),
    "国内零售量": ("国内零售量", "国内零售", "中国境内零售"),
}


def _normalized(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def _period(text: str) -> str:
    def replace(match: re.Match) -> str:
        year, month, day_cn, day_iso = match.groups()
        day = day_cn or day_iso
        return f"{year}-{int(month):02d}" + (f"-{int(day):02d}" if day else "")
    return _DATE.sub(replace, text)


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
