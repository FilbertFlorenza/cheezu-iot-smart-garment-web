from __future__ import annotations

import json
import uuid
import urllib.error
import urllib.request
from typing import Any

from settings import Settings


class DashboardClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def deliver(self, inspection_id: str, payload: dict[str, Any], image: bytes) -> None:
        boundary = f"----garment-{uuid.uuid4().hex}"
        body = self._multipart(boundary, payload, image)
        request = urllib.request.Request(
            self.settings.dashboard_api_url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.settings.dashboard_api_token}",
                "Accept": "application/json",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "X-Request-Id": inspection_id,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(
                request,
                timeout=self.settings.dashboard_timeout_seconds,
            ) as response:
                if 200 <= response.status < 300:
                    return
        except urllib.error.HTTPError as error:
            response_data = self._read_json(error)
            if error.code == 409:
                if response_data.get("error", {}).get("code") == "DUPLICATE_INSPECTION":
                    return
            detail = self._error_detail(response_data)
            raise RuntimeError(f"Dashboard returned HTTP {error.code}: {detail}") from error
        except urllib.error.URLError as error:
            raise RuntimeError(f"Could not reach dashboard: {error.reason}") from error

        raise RuntimeError("Dashboard returned an unexpected response.")

    @staticmethod
    def _multipart(boundary: str, payload: dict[str, Any], image: bytes) -> bytes:
        marker = boundary.encode("ascii")
        json_payload = json.dumps(payload, separators=(",", ":"), ensure_ascii=True)
        parts = [
            b"--" + marker + b"\r\n",
            b'Content-Disposition: form-data; name="payload"\r\n',
            b"Content-Type: application/json; charset=utf-8\r\n\r\n",
            json_payload.encode("utf-8") + b"\r\n",
            b"--" + marker + b"\r\n",
            b'Content-Disposition: form-data; name="image"; filename="inspection.jpg"\r\n',
            b"Content-Type: image/jpeg\r\n\r\n",
            image + b"\r\n",
            b"--" + marker + b"--\r\n",
        ]
        return b"".join(parts)

    @staticmethod
    def _read_json(error: urllib.error.HTTPError) -> dict[str, Any]:
        try:
            response = json.loads(error.read(4096).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
        return response if isinstance(response, dict) else {}

    @staticmethod
    def _error_detail(response: dict[str, Any]) -> str:
        api_error = response.get("error", {})
        if isinstance(api_error, dict):
            code = api_error.get("code")
            if isinstance(code, str):
                return code
        return "request rejected"
