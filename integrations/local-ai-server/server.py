from __future__ import annotations

import hmac
import json
import logging
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from uuid import uuid4

from dashboard import DashboardClient
from outbox import InspectionOutbox
from settings import Settings, load_settings
from vision import AIProviderError, VisionAnalyzer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger("local-ai-server")


class InspectionApplication:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.analyzer = VisionAnalyzer(settings)
        self.dashboard = DashboardClient(settings)
        self.outbox = InspectionOutbox(settings.outbox_path)
        self._stop = threading.Event()
        self._worker = threading.Thread(target=self._deliver_pending, daemon=True)

    def start(self) -> None:
        self._worker.start()

    def stop(self) -> None:
        self._stop.set()
        self._worker.join(timeout=2)

    def inspect(self, image: bytes, device_code: str) -> dict[str, object]:
        started = time.monotonic()
        analysis = self.analyzer.analyze(image)
        detections = analysis["detections"]
        elapsed_ms = int((time.monotonic() - started) * 1000)
        inspection_id = str(uuid4())
        payload = {
            "inspection_id": inspection_id,
            "device_code": device_code,
            "inspected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "overall_status": "DEFECT" if detections else "PASS",
            "defect_count": len(detections),
            "processing_time_ms": min(elapsed_ms, 600000),
            "model_version": self.settings.model_version,
            "metadata": {
                "source": "esp32-cam-local-ai",
                "analysis_provider": self.settings.ai_provider,
                "summary": analysis["summary"],
            },
            "detections": detections,
        }

        self.outbox.enqueue(inspection_id, payload, image)
        try:
            self.dashboard.deliver(inspection_id, payload, image)
            self.outbox.mark_delivered(inspection_id)
            dashboard_synced = True
        except Exception as error:
            self.outbox.record_failure(inspection_id, str(error))
            dashboard_synced = False
            logger.warning(
                "Dashboard delivery queued inspection_id=%s error=%s",
                inspection_id,
                error,
            )

        return {
            "inspection_id": inspection_id,
            "status": payload["overall_status"],
            "defect_count": payload["defect_count"],
            "summary": analysis["summary"],
            "processing_time_ms": elapsed_ms,
            "dashboard_synced": dashboard_synced,
        }

    def _deliver_pending(self) -> None:
        while not self._stop.wait(5):
            for item in self.outbox.claim_due():
                try:
                    self.dashboard.deliver(item.inspection_id, item.payload, item.image)
                    self.outbox.mark_delivered(item.inspection_id)
                    logger.info("Dashboard sync complete inspection_id=%s", item.inspection_id)
                except Exception as error:
                    self.outbox.record_failure(item.inspection_id, str(error))
                    logger.warning(
                        "Dashboard retry queued inspection_id=%s error=%s",
                        item.inspection_id,
                        error,
                    )


def create_handler(application: InspectionApplication, settings: Settings):
    class RequestHandler(BaseHTTPRequestHandler):
        server_version = "GarmentInspectionLocal/1.0"

        def do_GET(self) -> None:
            if urlparse(self.path).path == "/health":
                self._send_json(200, {"status": "ok", "provider": settings.ai_provider})
                return
            self._send_json(404, {"error": "NOT_FOUND"})

        def do_POST(self) -> None:
            if urlparse(self.path).path != "/api/inspect":
                self._send_json(404, {"error": "NOT_FOUND"})
                return

            supplied_token = self.headers.get("X-Device-Token", "")
            if not hmac.compare_digest(
                supplied_token.encode("utf-8"),
                settings.device_shared_token.encode("utf-8"),
            ):
                self._send_json(401, {"error": "UNAUTHENTICATED"})
                return

            content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type not in {"image/jpeg", "image/jpg"}:
                self._send_json(415, {"error": "JPEG_REQUIRED"})
                return

            try:
                content_length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(400, {"error": "INVALID_CONTENT_LENGTH"})
                return

            if content_length <= 0 or content_length > settings.max_image_bytes:
                self._send_json(413, {"error": "IMAGE_SIZE_INVALID"})
                return

            image = self.rfile.read(content_length)
            if len(image) != content_length or not image.startswith(b"\xff\xd8\xff"):
                self._send_json(400, {"error": "INVALID_JPEG"})
                return

            device_code = self.headers.get("X-Device-Code", settings.device_code).strip()
            if not device_code or len(device_code) > 50:
                self._send_json(400, {"error": "INVALID_DEVICE_CODE"})
                return

            try:
                result = application.inspect(image, device_code)
            except AIProviderError as error:
                logger.warning(
                    "AI provider request failed device_code=%s provider=%s error_code=%s provider_code=%s",
                    device_code,
                    settings.ai_provider,
                    error.code,
                    error.provider_code or "unknown",
                )
                self._send_json(
                    error.status_code,
                    {"error": error.code, "message": error.public_message},
                )
                return
            except Exception:
                logger.exception("Inspection analysis failed device_code=%s", device_code)
                self._send_json(
                    502,
                    {
                        "error": "ANALYSIS_FAILED",
                        "message": "Image analysis failed. Check the local AI server logs.",
                    },
                )
                return

            self._send_json(200, result)

        def _send_json(self, status: int, data: dict[str, object]) -> None:
            body = json.dumps(data, ensure_ascii=True).encode("utf-8")
            logger.info(
                "HTTP response status=%d json=%s",
                status,
                body.decode("utf-8"),
            )
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format_string: str, *args: object) -> None:
            logger.info("client=%s %s", self.client_address[0], format_string % args)

    return RequestHandler


def main() -> None:
    settings = load_settings()
    application = InspectionApplication(settings)
    server = ThreadingHTTPServer(
        (settings.host, settings.port),
        create_handler(application, settings),
    )
    server.daemon_threads = True
    application.start()
    logger.info(
        "Listening on %s:%s provider=%s",
        settings.host,
        settings.port,
        settings.ai_provider,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down")
    finally:
        server.shutdown()
        server.server_close()
        application.stop()


if __name__ == "__main__":
    main()
