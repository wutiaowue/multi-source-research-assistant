import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.daily import daily_router
from app.daily_news import run_scheduled, scheduled_slot
from app.services.daily import DailyArchive, DailyStore, parse_issue, refresh

ARTICLE = {
    "title": "Test title",
    "summary": "Test summary",
    "source": {"name": "Example publisher"},
    "links": {"original": "https://example.com/story", "aihot": "https://aihot.news/items/example"},
    "id": "test-story",
    "attribution": {"name": "AIHOT", "url": "https://aihot.news/items/example"},
}


def report(day="2026-01-02"):
    return {
        "schemaVersion": 1,
        "report": {
            "date": day, "generatedAt": f"{day}T00:00:00Z",
            "links": {"aihot": f"https://aihot.news/daily/{day}"},
            "lead": {"title": "Test lead", "leadParagraph": "Test lead summary"},
            "sections": [{"label": "AI 模型", "items": [ARTICLE]}], "flashes": [],
        },
    }


class DailyParseTests(unittest.TestCase):
    def test_extracts_and_deduplicates_section_flash_and_highlight(self):
        payload = report()
        payload["report"]["flashes"] = [{
            **ARTICLE, "id": "alternative-id",
            "links": {"original": "https://example.com/story#detail"},
            "publishedAt": "2026-01-01T23:03:00Z",
        }]
        payload["report"]["highlights"] = [ARTICLE, {"title": "Extra highlight"}]
        issue = parse_issue(payload)
        self.assertEqual(issue["lead_summary"], "Test lead summary")
        self.assertEqual(len(issue["items"]), 2)
        item = issue["items"][0]
        self.assertEqual(item["original_url"], "https://example.com/story")
        self.assertEqual(item["canonical_url"], "https://aihot.news/items/example")
        self.assertEqual(item["attribution"]["name"], "AIHOT")
        self.assertEqual(item["source"], "Example publisher")
        self.assertEqual(item["summary"], "Test summary")
        self.assertEqual(item["published_at"], "2026-01-01T23:03:00Z")
        self.assertEqual(item["category"], "AI 模型")
        self.assertIsNone(issue["items"][1]["source"])

    def test_leaves_missing_fields_empty_and_rejects_aggregator_or_unsafe_urls(self):
        payload = report()
        payload["report"]["sections"][0]["items"] = [
            {"title": f"Article {i}", "links": {"aihot": ARTICLE["links"]["aihot"], "original": original}}
            for i, original in enumerate((
                None, "https://aihot.news/daily", "https://en.aihot.news/items/foo",
                "https://aihot.virxact.com/daily", "javascript:alert(1)",
                "https://user@example.com/story", "https://example.com:99999/", "https://%61ihot.news/items/foo",
            ))
        ]
        for item in parse_issue(payload)["items"]:
            self.assertIsNone(item["original_url"])
            self.assertIsNone(item["source"])
            self.assertIsNone(item["summary"])
            self.assertIsNone(item["published_at"])

    def test_distinguishes_valid_empty_issue_from_malformed_feed(self):
        payload = report()
        payload["report"]["sections"] = []
        self.assertEqual(parse_issue(payload)["items"], [])
        del payload["report"]["flashes"]
        with self.assertRaises(ValueError):
            parse_issue(payload)


class DailyStorageTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = DailyStore(Path(directory.name) / "daily.sqlite3")
        self.store.start()

    def test_repeated_refresh_uses_etags_and_failure_preserves_success(self):
        attempts = []
        mode = "normal"

        def upstream(request):
            is_latest = request.url.path.endswith("/latest")
            etag = '"latest-v1"' if is_latest else '"dates-v1"'
            attempts.append((request.url.path, request.headers.get("If-None-Match")))
            if is_latest and mode == "http failure":
                return httpx.Response(429, headers={"Retry-After": "90"})
            if is_latest and mode == "bad payload":
                return httpx.Response(200, json={"report": None})
            if request.headers.get("If-None-Match") == etag:
                return httpx.Response(304)
            data = report() if is_latest else {"items": [{"date": "2026-01-01"}, {"date": "2026-01-01"}]}
            return httpx.Response(200, headers={"ETag": etag}, json=data)

        with httpx.Client(transport=httpx.MockTransport(upstream)) as http:
            self.assertEqual(refresh(self.store, http), refresh(self.store, http))
            self.assertEqual(attempts[2:], [
                ("/api/v1/dailies/latest", '"latest-v1"'), ("/api/v1/dailies", '"dates-v1"'),
            ])
            success = DailyStore(self.store.path).load()
            self.assertEqual(success["dates"], ["2026-01-01"])
            self.assertEqual(len(success["latest"]["items"]), 1)
            for failure_mode in ("http failure", "bad payload"):
                mode = failure_mode
                with self.assertLogs("app.services.daily", "ERROR"):
                    self.assertIsNone(refresh(self.store, http))
                failed = self.store.load()
                self.assertEqual(failed["latest"], success["latest"])
                self.assertEqual(failed["dates"], success["dates"])
                self.assertEqual(failed["last_success_at"], success["last_success_at"])
                self.assertTrue(failed["last_error"])
            mode = "normal"
            self.assertIsNotNone(refresh(self.store, http))
            self.assertIsNone(self.store.load()["last_error"])

    def test_api_empty_latest_and_historical_date(self):
        app = FastAPI()
        app.include_router(daily_router(self.store))
        with TestClient(app) as browser:
            self.assertEqual(browser.get("/api/daily").json()["issue"], None)
            self.store.save("2026-01-02", latest=parse_issue(report()), dates=["2026-01-01"],
                            last_success_at="2026-01-02T00:30:15Z", last_error="test error")
            response = browser.get("/api/daily").json()
            self.assertEqual(response["issue"]["date"], "2026-01-02")
            self.assertEqual(response["last_success_at"], "2026-01-02T00:30:15Z")
            self.assertTrue(response["fetch_failed"])
            self.assertEqual(browser.get("/api/daily", params={"date": "invalid"}).status_code, 404)
            with patch.object(DailyArchive, "read", return_value=parse_issue(report("2026-01-01"))) as archive:
                self.assertEqual(browser.get("/api/daily?date=2026-01-01").json()["issue"]["date"], "2026-01-01")
                archive.assert_called_once_with("2026-01-01")
            with patch.object(DailyArchive, "read", side_effect=httpx.ConnectError("offline")):
                self.assertEqual(browser.get("/api/daily?date=2026-01-01").status_code, 502)

    def test_archive_revalidates_and_never_mixes_dates(self):
        attempts = []

        def upstream(request):
            day = request.url.path.rsplit("/", 1)[-1]
            etag = request.headers.get("If-None-Match")
            attempts.append((day, etag))
            if etag:
                return httpx.Response(304)
            return httpx.Response(200, headers={"ETag": '"history-v1"', "Cache-Control": "max-age=0"},
                                  json=report(day))

        archive = DailyArchive()
        with patch("app.services.daily.client",
                   side_effect=lambda: httpx.Client(transport=httpx.MockTransport(upstream))):
            self.assertEqual(archive.read("2026-01-01"), archive.read("2026-01-01"))
            self.assertEqual(archive.read("2025-12-31")["date"], "2025-12-31")
        self.assertEqual(attempts, [
            ("2026-01-01", None), ("2026-01-01", '"history-v1"'), ("2025-12-31", None),
        ])

    def test_scheduler_uses_beijing_cutoff_and_claims_each_slot_once(self):
        before = datetime.fromisoformat("2026-01-02T08:29:59+08:00")
        after = datetime.fromisoformat("2026-01-02T08:30:00+08:00")
        self.assertEqual(scheduled_slot(before).isoformat(), "2026-01-01T00:30:00+00:00")
        self.assertEqual(scheduled_slot(after).isoformat(), "2026-01-02T00:30:00+00:00")
        with patch("app.daily_news.fetch_latest") as grab:
            with ThreadPoolExecutor(max_workers=2) as workers:
                attempts = [workers.submit(run_scheduled, self.store, scheduled_slot(after)) for _ in range(2)]
                for attempt in attempts:
                    attempt.result()
            run_scheduled(DailyStore(self.store.path), scheduled_slot(after))
            run_scheduled(self.store, scheduled_slot(before))
            grab.assert_called_once_with(self.store)


if __name__ == "__main__":
    unittest.main()
