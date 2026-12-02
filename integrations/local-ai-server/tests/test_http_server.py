import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import create_handler
from settings import Settings
from vision import AIProviderError


class FakeApplication:
    def __init__(self):
        self.received = None
        self.error = None

    def inspect(self, image, device_code):
        if self.error is not None:
            raise self.error
        self.received = (image, device_code)
        return {
            "inspection_id": "inspection-1",
            "status": "DEFECT",
            "defect_count": 1,
            "summary": "Visible hole",
            "processing_time_ms": 100,
            "dashboard_synced": True,
        }


def server_settings():
    return Settings(
        host="127.0.0.1",
        port=0,
        device_code="DEVICE-001",
        device_shared_token="test-token",
        max_image_bytes=1024,
        ai_provider="ollama",
        ai_timeout_seconds=10,
        anthropic_api_key="",
        anthropic_model="test",
        openai_api_key="",
        openai_model="test",
        ollama_base_url="http://127.0.0.1:11434",
        ollama_model="test",
        dashboard_api_url="http://127.0.0.1:8000/api/v1/inspections/results",
        dashboard_api_token="test-token",
        dashboard_timeout_seconds=10,
        outbox_path=Path("unused.sqlite3"),
    )


class HttpServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = FakeApplication()
        cls.server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            create_handler(cls.application, server_settings()),
        )
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def test_rejects_missing_device_token(self):
        request = urllib.request.Request(
            self.base_url + "/api/inspect",
            data=b"\xff\xd8\xffimage",
            headers={"Content-Type": "image/jpeg"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request)
        with error.exception:
            self.assertEqual(error.exception.code, 401)

    def test_accepts_authorized_jpeg_and_returns_analysis(self):
        image = b"\xff\xd8\xffimage"
        request = urllib.request.Request(
            self.base_url + "/api/inspect",
            data=image,
            headers={
                "Content-Type": "image/jpeg",
                "X-Device-Token": "test-token",
                "X-Device-Code": "DEVICE-009",
            },
            method="POST",
        )
        with self.assertLogs("local-ai-server", level="INFO") as captured_logs:
            with urllib.request.urlopen(request) as response:
                response_body = response.read()
                result = json.loads(response_body)

        self.assertEqual(result["status"], "DEFECT")
        self.assertEqual(self.application.received, (image, "DEVICE-009"))
        self.assertTrue(
            any(
                "HTTP response status=200 json=" + response_body.decode("utf-8") in log_line
                for log_line in captured_logs.output
            )
        )

    def test_returns_actionable_provider_error_without_raw_provider_body(self):
        self.application.error = AIProviderError(
            "AI_QUOTA_EXCEEDED",
            503,
            "AI provider has no remaining credits. Add API credits or configure a local vision model.",
            "credit_balance_exhausted",
        )
        request = urllib.request.Request(
            self.base_url + "/api/inspect",
            data=b"\xff\xd8\xffimage",
            headers={
                "Content-Type": "image/jpeg",
                "X-Device-Token": "test-token",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request) as response:
                self.fail(f"Expected HTTP 503, got {response.status}")
        except urllib.error.HTTPError as error:
            with error:
                result = json.loads(error.read())
                self.assertEqual(error.code, 503)
                self.assertEqual(result["error"], "AI_QUOTA_EXCEEDED")
                self.assertNotIn("credit_balance_exhausted", json.dumps(result))
        finally:
            self.application.error = None


if __name__ == "__main__":
    unittest.main()
