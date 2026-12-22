from datetime import date, datetime
from urllib.parse import urlsplit


def text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def object_fields(value):
    return value if isinstance(value, dict) else {}


def array(value):
    if not isinstance(value, list):
        raise ValueError("AIHOT 日报列表格式异常")
    return value


def issue_date(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("AIHOT 日报日期无效")
    return value


def link(value, *, original=False):
    value = text(value)
    if not value or any(char.isspace() or ord(char) < 32 for char in value) or "\\" in value:
        return None
    try:
        url = urlsplit(value)
        host = (url.hostname or "").encode("idna").decode("ascii").lower().rstrip(".")
        if url.scheme not in ("http", "https") or not host or "%" in host or url.username is not None or url.port == 0:
            return None
    except ValueError:
        return None
    if original and any(
        host == domain or host.endswith("." + domain) for domain in ("aihot.news", "aihot.virxact.com")
    ):
        return None
    return value


def timestamp(value):
    value = text(value)
    try:
        return value if value and datetime.fromisoformat(value).tzinfo else None
    except ValueError:
        return None


def provenance(entry):
    attribution = object_fields(entry.get("attribution"))
    return {
        "canonical_url": link(object_fields(entry.get("links")).get("aihot")),
        "attribution": {"name": text(attribution.get("name")), "url": link(attribution.get("url"))},
    }


def parse_issue(payload):
    report = object_fields(object_fields(payload).get("report"))
    day = issue_date(report.get("date"))
    items = []

    def add(entries, category):
        for raw in array(entries):
            entry = object_fields(raw)
            title = text(entry.get("title"))
            if not title:
                raise ValueError("AIHOT 日报条目缺少标题")
            item = {
                "id": text(entry.get("id")),
                "title": title,
                "summary": text(entry.get("summary")),
                "source": text(object_fields(entry.get("source")).get("name")),
                "original_url": link(object_fields(entry.get("links")).get("original"), original=True),
                "published_at": timestamp(entry.get("publishedAt")),
                "category": category,
                **provenance(entry),
            }
            for existing in items:
                if same_story(existing, item):
                    existing.update({key: value for key, value in item.items() if not existing[key] and value})
                    break
            else:
                items.append(item)

    for section in array(report.get("sections")):
        section = object_fields(section)
        add(section.get("items"), text(section.get("label")))
    add(report.get("flashes"), "快讯")
    add(report.get("highlights", []), "今日看点")
    lead = object_fields(report.get("lead"))
    return {
        "date": day,
        "generated_at": timestamp(report.get("generatedAt")),
        "lead_title": text(lead.get("title")),
        "lead_summary": text(lead.get("leadParagraph")),
        "items": items,
        **provenance(report),
    }


def same_story(left, right):
    if left["id"] and left["id"] == right["id"]:
        return True
    if left["original_url"] and right["original_url"]:
        if left["original_url"].split("#")[0] == right["original_url"].split("#")[0]:
            return True
    return (left["source"] or "").casefold() == (right["source"] or "").casefold() and (
        " ".join(left["title"].casefold().split()) == " ".join(right["title"].casefold().split())
    )
