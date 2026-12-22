"""Run the production API against a scripted model and external search fixtures."""

import io
import json
from zipfile import ZipFile

import httpx

from tests.e2e_fixtures import TEST_ROOT


def mineru_test_transport():
    uploads = {}
    polls = {}

    def respond(request):
        if request.url.host == "mineru.net":
            assert request.headers["Authorization"] == "Bearer mineru-fixture"
        else:
            assert "Authorization" not in request.headers
        if request.url.path == "/api/v4/file-urls/batch":
            assert request.method == "POST"
            body = json.loads(request.content)
            assert body["model_version"] == "vlm"
            file, = body["files"]
            filename = file["name"]
            assert filename in {"样例.docx", "扫描样例.pdf"}
            assert bool(file.get("is_ocr")) == filename.endswith(".pdf")
            batch = f"batch-{len(uploads)}"
            uploads[batch] = filename
            return httpx.Response(200, json={"code": 0, "data": {
                "batch_id": batch, "file_urls": [f"https://storage.example/{batch}"],
            }})
        batch = request.url.path.rsplit("/", 1)[-1]
        filename = uploads[batch]
        if request.url.host == "storage.example":
            assert request.method == "PUT" and "Content-Type" not in request.headers
            assert request.content == (TEST_ROOT / filename).read_bytes()
            assert int(request.headers["Content-Length"]) == len(request.content)
            assert "Transfer-Encoding" not in request.headers
            polls[batch] = 0
            return httpx.Response(200)
        if request.url.host == "mineru.net":
            assert request.method == "GET"
            assert request.url.path == f"/api/v4/extract-results/batch/{batch}"
            polls[batch] += 1
            item = {"state": "running"} if polls[batch] == 1 else {
                "state": "done", "full_zip_url": f"https://cdn.example/{batch}",
            }
            return httpx.Response(200, json={"code": 0, "data": {"extract_result": [item]}})
        assert request.url.host == "cdn.example" and polls[batch] == 2
        text = "口径 173" if filename.endswith(".docx") else (
            "PDF 527。2026 年 10 月国内零售量 8000 辆，指中国境内终端消费者的购车数量。"
        )
        output = io.BytesIO()
        with ZipFile(output, "w") as archive:
            archive.writestr("result/full.md", f"# {text}")
            archive.writestr("result/document_content_list.json", json.dumps(
                [{"type": "text", "text": text, "page_idx": int(filename.endswith(".pdf"))}], ensure_ascii=False
            ))
        return httpx.Response(200, content=output.getvalue())

    return httpx.MockTransport(respond)
