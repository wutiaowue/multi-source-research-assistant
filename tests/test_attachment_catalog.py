import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event
from unittest.mock import patch

from app.api.task_uploads import stage_saved_attachments
from tests.message_fixture import MessageFixture


class AttachmentCatalogTests(MessageFixture):
    def test_upload_catalog_lists_only_authenticated_metadata_and_reuses_selected_version(self):
        first = self.complete(self.submit("来源旧版", attachment="旧版正文"))
        other = self.complete(self.submit("来源新版", attachment="另一会话的正文"))
        self.assertEqual(self.client.get("/api/uploads", headers={"X-App-Token": ""}).status_code, 401)
        response = self.client.get("/api/uploads?limit=1")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        page = response.json()
        next_page = self.client.get(f"/api/uploads?limit=1&offset={page['next_offset']}").json()
        newest, oldest = page["uploads"][0], next_page["uploads"][0]
        self.assertIsNone(next_page["next_offset"])
        self.assertEqual(newest["session_id"], other["session_id"])
        self.assertEqual(oldest["session_id"], first["session_id"])
        self.assertEqual(set(oldest), {"upload_id", "session_id", "name", "size", "created_at"})
        self.assertEqual(oldest["size"], len("旧版正文".encode()))
        self.assertNotEqual(oldest["upload_id"], newest["upload_id"])
        self.assertEqual(oldest["name"], newest["name"])
        with self.browser() as client:
            response = client.post("/api/tasks", data={
                "question": "跨会话复用", "catalog_upload_ids": oldest["upload_id"],
            }, files={"files": ("补充.txt", b"new")})
            self.assertEqual(response.status_code, 202, response.text)
            result = response.json()
            self.assertNotEqual(result["session_id"], first["session_id"])
            with client.websocket_connect(f"/ws/{result['id']}") as ws:
                while result["state"] in {"queued", "running"}:
                    result = ws.receive_json()
        self.assertEqual(result["state"], "completed")
        files = self.observed["跨会话复用"][1]
        self.assertEqual(files["记录.txt"].read_text(encoding="utf-8"), "旧版正文")
        self.assertEqual(files["补充.txt"].read_bytes(), b"new")
        self.assertTrue(files["记录.txt"].is_relative_to(self.folder / result["session_id"] / "uploads"))

    def test_catalog_hides_orphans_and_missing_files_and_retains_copies(self):
        first = self.complete(self.submit("来源", attachment="来源正文"))
        entry = self.client.get("/api/uploads").json()["uploads"][0]
        self.complete(self.submit("编辑来源", first["session_id"], edit_task_id=first["id"]))
        self.assertEqual(self.client.get("/api/uploads").json()["uploads"], [entry])
        pending = self.pending()
        self.assertEqual(self.client.get("/api/uploads").json()["uploads"], [entry])
        self.assertEqual(self.client.post(f"/api/tasks/{pending['id']}/recall").status_code, 200)
        self.assertEqual(self.client.get("/api/uploads").json()["uploads"], [entry])
        target = self.complete(self.submit("跨会话副本", catalog_upload_ids=entry["upload_id"]))
        self.assertEqual(self.client.delete(f"/api/history/{first['session_id']}").status_code, 200)
        remaining = self.client.get("/api/uploads").json()["uploads"]
        self.assertEqual([item["session_id"] for item in remaining], [target["session_id"]])
        with closing(sqlite3.connect(self.folder / "history.sqlite3")) as database:
            marked = database.execute("SELECT storage_id FROM uploads WHERE deleted_at IS NOT NULL").fetchall()
        self.assertCountEqual(marked, [(first["id"],), (pending["id"],)])
        missing = self.folder / target["session_id"] / "uploads" / target["id"] / "0.txt"
        missing.unlink()
        self.assertEqual(self.client.get("/api/uploads").json()["uploads"], [])
        for upload in (entry, remaining[0]):
            response = self.client.post("/api/tasks", data={
                "question": "不可复用", "catalog_upload_ids": upload["upload_id"],
            })
            self.assertEqual(response.status_code, 409, response.text)
            self.assertEqual(response.json()["code"], "ATTACHMENT_UNAVAILABLE")

    def test_catalog_reuse_validates_target_and_existing_limits(self):
        self.complete(self.submit("来源", attachment="abcd"))
        upload_id = self.client.get("/api/uploads").json()["uploads"][0]["upload_id"]
        other = self.complete(self.submit("已有目标"))
        accepted = self.complete(self.submit("加入已有目标", other["session_id"], catalog_upload_ids=upload_id))
        self.assertEqual(accepted["session_id"], other["session_id"])
        data = {"question": "上限", "catalog_upload_ids": upload_id}
        with patch("app.api.task_uploads.MAX_SESSION_UPLOAD_BYTES", 3):
            response = self.client.post("/api/tasks", data=data)
        self.assertEqual(response.status_code, 413)
        response = self.client.post("/api/tasks", data=data, files={"files": ("记录.txt", b"a")})
        self.assertEqual(response.status_code, 422)
        with self.browser() as client:
            response = client.post("/api/tasks", data={**data, "session_id": other["session_id"]})
            self.assertEqual(response.status_code, 202, response.text)
            self.assertEqual(response.json()["session_id"], other["session_id"])
            response = client.post("/api/tasks", data={**data, "session_id": "a" * 32})
            self.assertEqual(response.status_code, 404)

    def test_deleting_source_during_catalog_copy_rejects_task_and_cleans_staging(self):
        first = self.complete(self.submit("待删除来源", attachment="来源正文"))
        upload_id = self.client.get("/api/uploads").json()["uploads"][0]["upload_id"]
        copied = Event()
        resume = Event()
        staged = []

        def paused_copy(sources, folder, remaining):
            result = stage_saved_attachments(sources, folder, remaining)
            staged.append(folder)
            copied.set()
            if not resume.wait(6):
                raise TimeoutError("test did not resume attachment copy")
            return result

        with (
            ThreadPoolExecutor() as pool,
            patch("app.api.task_uploads.stage_saved_attachments", side_effect=paused_copy),
        ):
            pending = pool.submit(self.client.post, "/api/tasks", data={
                "question": "复制时删除来源", "catalog_upload_ids": upload_id,
            })
            try:
                self.assertTrue(copied.wait(6))
                self.assertEqual(self.client.delete(f"/api/history/{first['session_id']}").status_code, 200)
            finally:
                resume.set()
            response = pending.result(timeout=6)
        self.assertEqual(response.status_code, 409, response.text)
        self.assertFalse(staged[0].exists())
        self.assertEqual(self.history(), [])

    def test_history_attachment_reuse_preserves_the_selected_version_and_edits(self):
        first = self.complete(self.submit("第一版", attachment="原附件"))
        sid = first["session_id"]
        self.complete(self.submit("第二版", sid, attachment="新版附件"))
        reference = json.dumps([{"task_id": first["id"], "name": "记录.txt"}])
        with self.browser() as restarted:
            self.client = restarted
            reused = self.complete(self.submit("复用旧版", sid, reuse_files=reference))
            self.assertEqual(self.observed["复用旧版"][1]["记录.txt"].read_text(encoding="utf8"), "原附件")
            self.assertEqual(self.history()[0]["turns"][-1]["attachments"], ["记录.txt"])
            self.complete(self.submit("编辑复用", sid, edit_task_id=reused["id"]))
            self.assertEqual(self.observed["编辑复用"][1]["记录.txt"].read_text(encoding="utf8"), "原附件")

    def test_history_attachment_reuse_requires_a_stored_file_from_the_target_session(self):
        first = self.complete(self.submit("来源", attachment="原附件"))
        other = self.complete(self.submit("另一会话"))
        sid = first["session_id"]
        reference = {"task_id": first["id"], "name": "记录.txt"}
        for target, name, status in (
            (other["session_id"], "记录.txt", 409), (sid, "没有的附件.txt", 409), (None, "记录.txt", 422),
        ):
            with self.subTest(target=target, name=name):
                data = {"question": "不应发送", "reuse_files": json.dumps([{**reference, "name": name}])}
                if target:
                    data["session_id"] = target
                self.assertEqual(self.client.post("/api/tasks", data=data).status_code, status)
        (self.folder / sid / "uploads" / first["id"] / "0.txt").unlink()
        response = self.client.post("/api/tasks", data={
            "question": "文件已移除", "session_id": sid, "reuse_files": json.dumps([reference]),
        })
        self.assertEqual(response.status_code, 409)
        self.assertEqual(sum(len(item["turns"]) for item in self.history()), 2)

    def test_history_attachment_reuse_can_mix_with_uploads_and_respects_quota(self):
        first = self.complete(self.submit("来源", attachment="abcd"))
        sid = first["session_id"]
        data = {"question": "混合附件", "session_id": sid, "reuse_files": json.dumps([
            {"task_id": first["id"], "name": "记录.txt"},
        ])}
        file = {"files": ("补充.md", b"new")}
        with patch("app.api.task_uploads.MAX_SESSION_UPLOAD_BYTES", 7):
            rejected = self.client.post("/api/tasks", data=data, files=file)
            self.assertEqual(rejected.status_code, 413)
        self.assertEqual([item.name for item in (self.folder / sid / "uploads").iterdir()], [first["id"]])
        self.assertEqual(len(self.history()[0]["turns"]), 1)
        accepted = self.client.post("/api/tasks", data=data, files=file)
        self.assertEqual(accepted.status_code, 202, accepted.text)
        self.complete(accepted.json())
        files = self.observed["混合附件"][1]
        self.assertEqual(files["记录.txt"].read_bytes(), b"abcd")
        self.assertEqual(files["补充.md"].read_bytes(), b"new")
