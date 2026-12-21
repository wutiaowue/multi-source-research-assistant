import argparse
import asyncio
import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .config import ROOT
from .services.daily import DailyStore, client, refresh


LOG = logging.getLogger(__name__)
DAY = timedelta(days=1)


def scheduled_slot(now: datetime):
    utc = now.astimezone(UTC)
    cutoff = utc.replace(hour=0, minute=30, second=0, microsecond=0)
    return cutoff if utc >= cutoff else cutoff - DAY


def fetch_latest(store: DailyStore):
    with client() as http:
        issue = refresh(store, http)
    if issue is not None:
        LOG.info("AI 日报 %s 已更新，共 %d 条新闻", issue["date"], len(issue["items"]))
    return issue


def run_scheduled(store: DailyStore, slot: datetime):
    if store.claim_slot(slot):
        fetch_latest(store)


async def schedule(store: DailyStore):
    checked = None
    while True:
        slot = scheduled_slot(datetime.now(UTC))
        if slot != checked:
            try:
                await asyncio.to_thread(run_scheduled, store, slot)
                checked = slot
            except (OSError, sqlite3.Error):
                LOG.exception("AI 日报定时任务无法写入本地存储")
        remaining = (slot + DAY - datetime.now(UTC)).total_seconds()
        await asyncio.sleep(max(0, min(60, remaining)))


def main():
    parser = argparse.ArgumentParser(description="抓取并缓存最新 AI 日报")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "workspace-data")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    store = DailyStore(args.data_dir / "daily.sqlite3")
    store.start()
    return 0 if fetch_latest(store) is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
