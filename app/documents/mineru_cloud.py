"""Submit attachments to the hosted MinerU v4 precision parsing API."""

import asyncio
import json
from pathlib import Path, PurePosixPath
from tempfile import TemporaryFile
from typing import BinaryIO
from urllib.parse import quote
from zipfile import BadZipFile, ZipFile

from httpx import AsyncClient, HTTPError

API = "https://mineru.net/api/v4"
MAX_ARCHIVE_BYTES = 96 * 1024 * 1024
MAX_MEMBER_BYTES = 32 * 1024 * 1024
CHUNK_BYTES = 1024 * 1024


class MinerUCloudError(RuntimeError):
    """An attachment could not be parsed by MinerU Cloud."""


def _data(response):
    response.raise_for_status()
    result = response.json()
    if result["code"] != 0:
        raise MinerUCloudError("MinerU 云端 API 拒绝请求，请检查 Token、服务额度和文件。")
    return result["data"]


def _https_url(value: str) -> str:
    if not value.startswith("https://"):
        raise MinerUCloudError("MinerU 云端返回了无效的文件地址。")
    return value


def _read_result(payload: BinaryIO) -> tuple[str, str]:
    with ZipFile(payload) as archive:
        markdown = structure = None
        for member in archive.infolist():
            name = PurePosixPath(member.filename).name
            if name != "full.md" and name != "content_list.json" and not name.endswith("_content_list.json"):
                continue
            if member.file_size > MAX_MEMBER_BYTES:
                raise MinerUCloudError("MinerU 云端解析结果超出可读取大小。")
            text = archive.read(member).decode("utf-8-sig")
            if name == "full.md":
                markdown = text
            else:
                structure = text
        if markdown is None or structure is None:
            raise MinerUCloudError("MinerU 云端结果缺少 Markdown 或结构化内容。")
        json.loads(structure)
        return markdown, structure


async def _file_chunks(path: Path):
    with path.open("rb") as source:
        while chunk := await asyncio.to_thread(source.read, CHUNK_BYTES):
            yield chunk


async def parse_document(path: Path, filename: str, token: str) -> tuple[str, str]:
    if not token:
        raise MinerUCloudError("请在 .env 配置 MINERU_API_TOKEN 后重新读取 PDF 或 Word 附件。")
    headers = {"Authorization": f"Bearer {token}"}
    file = {"name": filename}
    if path.suffix.lower() == ".pdf":
        file["is_ocr"] = True

    try:
        async with asyncio.timeout(240), AsyncClient(timeout=45) as client:
            upload = _data(await client.post(
                f"{API}/file-urls/batch", headers=headers, json={"model_version": "vlm", "files": [file]},
            ))
            signed_url, = upload["file_urls"]
            put = await client.put(
                _https_url(signed_url), content=_file_chunks(path),
                headers={"Content-Length": str(path.stat().st_size)},
            )
            put.raise_for_status()
            batch = quote(upload["batch_id"], safe="")
            while True:
                result = _data(await client.get(f"{API}/extract-results/batch/{batch}", headers=headers))
                if result["extract_result"]:
                    item, = result["extract_result"]
                    if item["state"] == "done":
                        result_url = _https_url(item["full_zip_url"])
                        break
                    if item["state"] == "failed":
                        raise MinerUCloudError("MinerU 云端解析失败，请检查附件能否正常打开及服务额度。")
                await asyncio.sleep(2)

            with TemporaryFile() as payload:
                received = 0
                async with client.stream("GET", result_url, follow_redirects=True) as response:
                    response.raise_for_status()
                    async for chunk in response.aiter_bytes(chunk_size=CHUNK_BYTES):
                        received += len(chunk)
                        if received > MAX_ARCHIVE_BYTES:
                            raise MinerUCloudError("MinerU 云端结果包超出下载大小限制。")
                        payload.write(chunk)
                reader = asyncio.create_task(asyncio.to_thread(_read_result, payload))
                try:
                    return await asyncio.shield(reader)
                except asyncio.CancelledError:
                    await asyncio.gather(reader, return_exceptions=True)
                    raise
    except TimeoutError as exc:
        raise MinerUCloudError("等待 MinerU 云端解析超时，请稍后重试。") from exc
    except (HTTPError, KeyError, ValueError, TypeError, BadZipFile) as exc:
        raise MinerUCloudError("MinerU 云端请求或结果读取失败，请检查 Token、网络和服务状态。") from exc
