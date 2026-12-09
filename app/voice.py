import asyncio
import hashlib
import logging
import tarfile
from array import array
from contextlib import suppress
from functools import lru_cache
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from fastapi import WebSocket, WebSocketDisconnect

from .config import ROOT

logger = logging.getLogger(__name__)
MODEL_NAME = "sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01"
MODEL_DIR = ROOT / "workspace-data" / "models" / MODEL_NAME
MODEL_URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{MODEL_NAME}.tar.bz2"
MODEL_SHA256 = "b3b309f7ce4a737195fcc6963ea19b0653a7d3401580af5ae0d3e284cbb71f0b"
MODEL_FILES = ("model.int8.onnx", "tokens.txt")
SAMPLE_RATE = 16000
MAX_AUDIO_BYTES = SAMPLE_RATE * 2 * 300


def install_model():
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=MODEL_DIR.parent) as directory:
        temporary = Path(directory)
        archive_path = temporary / "model.tar.bz2"
        with urlopen(MODEL_URL, timeout=30) as response, archive_path.open("wb") as output:
            copyfileobj(response, output)
        with archive_path.open("rb") as archive_file:
            if hashlib.file_digest(archive_file, "sha256").hexdigest() != MODEL_SHA256:
                raise ValueError("语音模型校验失败")
        with tarfile.open(archive_path, "r:bz2") as archive:
            members = [archive.getmember(f"./{MODEL_NAME}/{name}") for name in MODEL_FILES]
            archive.extractall(temporary, members=members, filter="data")
        for name in MODEL_FILES:
            (temporary / MODEL_NAME / name).replace(MODEL_DIR / name)
    print(f"语音模型已安装：{MODEL_DIR}")


@lru_cache(maxsize=1)
def recognizer():
    missing = [name for name in MODEL_FILES if not (MODEL_DIR / name).is_file()]
    if missing:
        raise FileNotFoundError("未安装本地语音模型，请先运行 uv run --locked python -m app.voice。")
    import sherpa_onnx

    return sherpa_onnx.OnlineRecognizer.from_zipformer2_ctc(
        tokens=str(MODEL_DIR / "tokens.txt"),
        model=str(MODEL_DIR / "model.int8.onnx"),
        num_threads=1,
    )


def decode(engine, stream, audio: bytes | None) -> str:
    if audio is None:
        stream.accept_waveform(SAMPLE_RATE, [0.0] * (SAMPLE_RATE * 3 // 5))
        stream.input_finished()
    else:
        stream.accept_waveform(SAMPLE_RATE, [sample / 32768 for sample in array("h", audio)])
    while engine.is_ready(stream):
        engine.decode_stream(stream)
    return engine.get_result(stream).strip()


async def transcribe_voice(websocket: WebSocket):
    origin = websocket.headers.get("origin")
    host = websocket.headers.get("host")
    if origin and origin not in {f"http://{host}", f"https://{host}"}:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    try:
        engine = await asyncio.to_thread(recognizer)
        stream = engine.create_stream()
        await websocket.send_json({"kind": "ready"})
        previous = ""
        remaining = MAX_AUDIO_BYTES
        while True:
            timeout = 90 if remaining == MAX_AUDIO_BYTES else 20
            event = await asyncio.wait_for(websocket.receive(), timeout=timeout)
            if event["type"] == "websocket.disconnect":
                return
            audio = event.get("bytes")
            if event.get("text") == "stop":
                break
            if not audio or len(audio) > 8192 or len(audio) % 2:
                await websocket.close(code=1003)
                return
            remaining -= len(audio)
            text = await asyncio.to_thread(decode, engine, stream, audio)
            if text != previous:
                await websocket.send_json({"kind": "partial", "text": text})
                previous = text
            if remaining <= 0:
                break
        final = await asyncio.to_thread(decode, engine, stream, None)
        await websocket.send_json({"kind": "final", "text": final})
        await websocket.close()
    except WebSocketDisconnect:
        return
    except Exception as error:
        if isinstance(error, FileNotFoundError):
            message = str(error)
        elif isinstance(error, TimeoutError):
            message = "没有收到麦克风音频，请检查设备后重试。"
        else:
            logger.exception("Local voice transcription failed")
            message = "本地语音识别中断，请重试。"
        with suppress(WebSocketDisconnect):
            await websocket.send_json({"kind": "error", "message": message})
            await websocket.close(code=1011)


if __name__ == "__main__":
    install_model()
