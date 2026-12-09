from unittest import TestCase
from unittest.mock import patch

from fastapi import FastAPI, WebSocketDisconnect
from fastapi.testclient import TestClient

from app.voice import transcribe_voice


class VoiceTests(TestCase):
    def setUp(self):
        app = FastAPI()
        app.add_api_websocket_route("/ws/voice/transcribe", transcribe_voice)
        self.client = TestClient(app)
        self.url = "/ws/voice/transcribe"

    def test_sends_partial_before_stop_and_flushes_final(self):
        with patch("app.voice.recognizer") as recognizer, patch(
            "app.voice.decode", side_effect=["新能源", "新能源汽车", "新能源汽车销量"],
        ) as decode:
            with self.client.websocket_connect(self.url, headers={"origin": "http://testserver"}) as socket:
                self.assertEqual(socket.receive_json(), {"kind": "ready"})
                socket.send_bytes(b"\x00\x01")
                self.assertEqual(socket.receive_json(), {"kind": "partial", "text": "新能源"})
                socket.send_bytes(b"\x01\x00")
                self.assertEqual(socket.receive_json(), {"kind": "partial", "text": "新能源汽车"})
                socket.send_text("stop")
                self.assertEqual(socket.receive_json(), {"kind": "final", "text": "新能源汽车销量"})
        recognizer.return_value.create_stream.assert_called_once()
        self.assertEqual([call.args[-1] for call in decode.call_args_list], [b"\x00\x01", b"\x01\x00", None])

    def test_reports_missing_model_and_rejects_cross_origin(self):
        with patch("app.voice.recognizer", side_effect=FileNotFoundError("未安装本地语音模型")) as recognizer:
            with self.assertRaises(WebSocketDisconnect) as disconnect:
                with self.client.websocket_connect(self.url, headers={"origin": "http://example.org"}):
                    pass
            self.assertEqual(disconnect.exception.code, 1008)
            recognizer.assert_not_called()
            with self.client.websocket_connect(self.url) as socket:
                self.assertEqual(socket.receive_json(), {"kind": "error", "message": "未安装本地语音模型"})
