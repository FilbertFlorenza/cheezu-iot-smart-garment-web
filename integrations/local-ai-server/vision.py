from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.request
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from settings import Settings


ANALYSIS_INSTRUCTIONS = """You inspect fabric images for visible textile defects.
Return only one valid JSON object, without markdown or extra text, with this schema:
{"detections":[{"defect_class":"lowercase_snake_case","confidence":0.0}],"summary":"short LCD-friendly description"}

Look for visible holes, tears, stains, broken or missed stitches, slubs, color variation,
wrinkles, foreign fibers, and selvedge damage. Do not infer defects that are not visible.
Use an empty detections array when no defect is visible. Confidence must be a number from 0 to 1;
it is an estimate, not a calibrated measurement. Omit bounding boxes unless you can provide
reliable integer pixel coordinates. If included, use {"bounding_box":{"x":0,"y":0,"width":1,"height":1}}.
Keep summary under 80 characters and do not include newlines."""


class AIProviderError(RuntimeError):
    def __init__(
        self,
        code: str,
        status_code: int,
        public_message: str,
        provider_code: str | None = None,
    ) -> None:
        super().__init__(public_message)
        self.code = code
        self.status_code = status_code
        self.public_message = public_message
        self.provider_code = provider_code


class VisionAnalyzer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def analyze(self, image: bytes) -> dict[str, Any]:
        encoded_image = base64.b64encode(image).decode("ascii")
        if self.settings.ai_provider == "anthropic":
            raw = self._anthropic(encoded_image)
        elif self.settings.ai_provider == "openai":
            raw = self._openai(encoded_image)
        else:
            raw = self._ollama(encoded_image)
        return self._validate_result(raw)

    def _anthropic(self, image: str) -> str:
        body = {
            "model": self.settings.anthropic_model,
            "max_tokens": 700,
            "system": ANALYSIS_INSTRUCTIONS,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/jpeg",
                                "data": image,
                            },
                        },
                        {"type": "text", "text": "Inspect this fabric image."},
                    ],
                }
            ],
        }
        response = self._post_json(
            "https://api.anthropic.com/v1/messages",
            body,
            {
                "x-api-key": self.settings.anthropic_api_key,
                "anthropic-version": "2023-06-01",
            },
        )
        return self._text_content(response["content"])

    def _openai(self, image: str) -> str:
        body = {
            "model": self.settings.openai_model,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": ANALYSIS_INSTRUCTIONS,
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Inspect this fabric image."},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{image}",
                            },
                        },
                    ],
                },
            ],
        }
        response = self._post_json(
            "https://api.openai.com/v1/chat/completions",
            body,
            {"Authorization": f"Bearer {self.settings.openai_api_key}"},
        )
        return str(response["choices"][0]["message"]["content"])

    def _ollama(self, image: str) -> str:
        body = {
            "model": self.settings.ollama_model,
            "prompt": ANALYSIS_INSTRUCTIONS + "\nInspect this fabric image.",
            "images": [image],
            "stream": False,
            "format": "json",
        }
        response = self._post_json(
            f"{self.settings.ollama_base_url}/api/generate",
            body,
            {},
        )
        return str(response["response"])

    def _post_json(
        self,
        url: str,
        body: dict[str, Any],
        headers: dict[str, str],
    ) -> dict[str, Any]:
        request_headers = {"Content-Type": "application/json", "Accept": "application/json"}
        request_headers.update(headers)
        request = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers=request_headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.settings.ai_timeout_seconds) as response:
                parsed = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise self._provider_error(error) from error
        except urllib.error.URLError as error:
            raise RuntimeError(f"Could not reach AI provider: {error.reason}") from error

        if not isinstance(parsed, dict):
            raise RuntimeError("AI provider returned an unexpected response.")
        return parsed

    @staticmethod
    def _provider_error(error: urllib.error.HTTPError) -> AIProviderError:
        try:
            response = json.loads(error.read(4096).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            response = {}

        provider_error = response.get("error", {}) if isinstance(response, dict) else {}
        provider_code = None
        if isinstance(provider_error, dict):
            candidate = provider_error.get("code") or provider_error.get("type")
            if isinstance(candidate, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", candidate):
                provider_code = candidate

        quota_codes = {
            "insufficient_quota",
            "credit_balance_exhausted",
            "billing_hard_limit_reached",
        }
        if provider_code in quota_codes:
            return AIProviderError(
                "AI_QUOTA_EXCEEDED",
                503,
                "AI provider has no remaining credits. Add API credits or configure a local vision model.",
                provider_code,
            )
        if error.code == 429:
            return AIProviderError(
                "AI_PROVIDER_RATE_LIMITED",
                503,
                "AI provider is rate-limiting requests. Wait and try again.",
                provider_code,
            )
        if error.code in {401, 403}:
            return AIProviderError(
                "AI_PROVIDER_AUTH_FAILED",
                503,
                "AI provider rejected its credentials or access. Check the API key and model access.",
                provider_code,
            )
        return AIProviderError(
            "AI_PROVIDER_ERROR",
            503,
            "AI provider rejected the request. Check the configured model and provider logs.",
            provider_code,
        )

    @staticmethod
    def _text_content(content: Any) -> str:
        if not isinstance(content, list):
            raise RuntimeError("AI provider response did not contain text content.")
        text = "".join(
            str(block["text"])
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        )
        if not text:
            raise RuntimeError("AI provider returned empty analysis.")
        return text

    @staticmethod
    def _validate_result(raw: str) -> dict[str, Any]:
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE)
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as error:
            raise RuntimeError("AI response was not valid JSON.") from error

        if not isinstance(parsed, dict) or not isinstance(parsed.get("detections"), list):
            raise RuntimeError("AI response must contain a detections array.")
        if len(parsed["detections"]) > 100:
            raise RuntimeError("AI response contains more than 100 detections.")

        detections = []
        for item in parsed["detections"]:
            if not isinstance(item, dict):
                raise RuntimeError("AI returned an invalid detection.")
            defect_class = item.get("defect_class")
            confidence = item.get("confidence")
            if not isinstance(defect_class, str) or not defect_class.strip():
                raise RuntimeError("AI detection is missing defect_class.")
            if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
                raise RuntimeError("AI detection confidence must be numeric.")
            if not 0 <= confidence <= 1:
                raise RuntimeError("AI detection confidence must be between 0 and 1.")

            detection: dict[str, Any] = {
                "defect_class": re.sub(r"[^a-z0-9]+", "_", defect_class.lower()).strip("_")[:50],
                "confidence": float(
                    Decimal(str(confidence)).quantize(
                        Decimal("0.0001"),
                        rounding=ROUND_HALF_UP,
                    )
                ),
            }
            if not detection["defect_class"]:
                raise RuntimeError("AI returned an invalid defect class.")
            bbox = item.get("bounding_box")
            if bbox is not None:
                detection["bounding_box"] = VisionAnalyzer._validate_bbox(bbox)
            detections.append(detection)

        summary = parsed.get("summary", "Inspection complete")
        if not isinstance(summary, str):
            raise RuntimeError("AI summary must be text.")
        summary = " ".join(summary.split())[:80] or "Inspection complete"
        return {"detections": detections, "summary": summary}

    @staticmethod
    def _validate_bbox(bbox: Any) -> dict[str, int]:
        if not isinstance(bbox, dict):
            raise RuntimeError("AI bounding_box must be an object.")
        result: dict[str, int] = {}
        for field in ("x", "y", "width", "height"):
            value = bbox.get(field)
            minimum = 1 if field in {"width", "height"} else 0
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < minimum
                or value > 4294967295
            ):
                raise RuntimeError(f"AI bounding_box.{field} must be a valid integer.")
            result[field] = value
        return result
