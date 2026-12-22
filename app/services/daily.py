import json
import logging
import re
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

import httpx

API = "https://aihot.news/api/v1/dailies"
INDEX = f"{API}?limit=30"
LATEST = f"{API}/latest"
LOG = logging.getLogger(__name__)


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


def client():
    return httpx.Client(timeout=15, headers={"User-Agent": "multi-source-research-assistant/0.1"})


def fetch(http, url, etag):
    response = http.get(url, headers={"If-None-Match": etag} if etag else {})
    if response.status_code == 304 and etag:
        return response, None
    response.raise_for_status()
    return response, response.json()


class DailyStore:
    def __init__(self, path: Path):
        self.path = path

    def start(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS daily_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    payload TEXT NOT NULL,
                    attempted_at TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS daily_schedule (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    slot TEXT NOT NULL
                )
            """)

    def claim_slot(self, slot: datetime):
        with closing(sqlite3.connect(self.path)) as db, db:
            result = db.execute("""
                INSERT INTO daily_schedule VALUES (1, ?)
                ON CONFLICT(id) DO UPDATE SET slot = excluded.slot
                WHERE daily_schedule.slot < excluded.slot
            """, (slot.isoformat(),))
            return bool(result.rowcount)

    def load(self):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT payload FROM daily_state WHERE id = 1").fetchone()
        return json.loads(row[0]) if row else {}

    def save(self, attempted_at, **changes):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload, attempted_at FROM daily_state WHERE id = 1").fetchone()
            if row and attempted_at < row[1]:
                return
            state = json.loads(row[0]) if row else {}
            state.update(changes)
            db.execute("INSERT OR REPLACE INTO daily_state VALUES (1, ?, ?)",
                       (json.dumps(state, ensure_ascii=False), attempted_at))


def refresh(store: DailyStore, http):
    attempted_at = datetime.now(UTC).isoformat(timespec="microseconds")
    previous = store.load()
    try:
        response, payload = fetch(http, LATEST, previous.get("latest_etag"))
        latest = previous.get("latest") if response.status_code == 304 else parse_issue(payload)
        latest_etag = response.headers.get("ETag")
        if response.status_code == 304 and not latest_etag:
            latest_etag = previous["latest_etag"]
        if latest is None:
            raise ValueError("AIHOT 未返回可用的日报")

        response, payload = fetch(http, INDEX, previous.get("index_etag"))
        if response.status_code == 304:
            dates = previous["dates"]
            index_etag = response.headers.get("ETag", previous["index_etag"])
        else:
            dates = sorted({issue_date(object_fields(item).get("date"))
                            for item in array(object_fields(payload).get("items"))}, reverse=True)
            index_etag = response.headers.get("ETag")
    except (httpx.HTTPError, ValueError) as error:
        message = str(error) or type(error).__name__
        if isinstance(error, httpx.HTTPStatusError) and "Retry-After" in error.response.headers:
            message += f' (Retry-After={error.response.headers["Retry-After"]})'
        LOG.error("AI 日报抓取失败: %s", message)
        store.save(attempted_at, last_error=message)
        return None

    store.save(attempted_at, latest=latest, dates=dates, latest_etag=latest_etag, index_etag=index_etag,
               last_success_at=datetime.now(UTC).isoformat(), last_error=None)
    return latest


class DailyArchive:
    """Keep only the most recently viewed historical issue, with upstream revalidation."""

    def __init__(self):
        self.lock = Lock()
        self.issue = None
        self.etag = None
        self.expires_at = 0.0

    def read(self, day):
        with self.lock:
            previous = self.issue if self.issue and self.issue["date"] == day else None
            if previous and monotonic() < self.expires_at:
                return previous
            with client() as http:
                response, payload = fetch(http, f"{API}/{day}", self.etag if previous else None)
            unchanged = response.status_code == 304
            issue = previous if unchanged else parse_issue(payload)
            if not issue or issue["date"] != day:
                raise ValueError("AIHOT 返回了其他日期的日报")

            control = response.headers.get("Cache-Control", "").lower()
            if "no-store" in control:
                self.issue, self.etag, self.expires_at = None, None, 0.0
                return issue
            max_age = re.search(r"(?:^|,)\s*max-age=(\d+)", control)
            lifetime = int(max_age[1]) if max_age and "no-cache" not in control else 0
            self.etag = response.headers.get("ETag", self.etag if unchanged else None)
            self.issue = issue
            self.expires_at = monotonic() + lifetime
            return issue
