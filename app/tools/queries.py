import re
import unicodedata

from ..services.context import current_task

# Match quantities and standalone numbers, leaving periods and model IDs intact.
_QUANTITY = re.compile(
    r"(?<![A-Za-z0-9_./-])[-+]?\d+(?:[,，]\d{3})*(?:\.\d+)?"
    r"(?:\s*(?:[%％]|个百分点|[万亿千百]?\s*(?:辆|美元|元|吨|人|家|台|件|箱|倍)|[万亿])"
    r"|(?!\s*(?:年|月|日|天|周|季度|小时))(?=$|[\s,，。；;、”\"）)？！?!]))"
)
_DATE = re.compile(r"\d{4}(?:\s*年\s*\d{1,2}\s*月\s*\d{1,2}日?|[-/.]\d{1,2}[-/.]\d{1,2})(?![\d月])")


def _amount(match: re.Match) -> str:
    return re.sub(r"[\s,]", "", unicodedata.normalize("NFKC", match[0]))


def neutral_query(query: str) -> str:
    question = current_task.get().question
    supplied = {_amount(m) for m in _QUANTITY.finditer(question)}

    def keep_supplied(match: re.Match) -> str:
        value = _amount(match)
        if value in supplied or re.fullmatch(r"(?:19|20)\d{2}(?:\.(?:0?[1-9]|1[0-2]))?", value):
            return match[0]
        return " "

    if re.search(r"发布(?:日期|时间)|何时发布|哪天发布", question):
        supplied.update(_amount(m) for m in _DATE.finditer(question))
        query = _DATE.sub(keep_supplied, query)
    cleaned = _QUANTITY.sub(keep_supplied, query)
    return " ".join(cleaned.split())
