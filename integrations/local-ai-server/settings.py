from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key.strip()] = value
    return values


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    device_code: str
    device_shared_token: str
    max_image_bytes: int
    ai_provider: str
    ai_timeout_seconds: int
    anthropic_api_key: str
    anthropic_model: str
    openai_api_key: str
    openai_model: str
    ollama_base_url: str
    ollama_model: str
    dashboard_api_url: str
    dashboard_api_token: str
    dashboard_timeout_seconds: int
    outbox_path: Path

    @property
    def model_version(self) -> str:
        if self.ai_provider == "anthropic":
            return self.anthropic_model
        if self.ai_provider == "openai":
            return self.openai_model
        return self.ollama_model


def load_settings() -> Settings:
    file_values = _read_env_file(BASE_DIR / ".env")

    def value(key: str, default: str = "") -> str:
        return os.environ.get(key, file_values.get(key, default)).strip()

    provider = value("AI_PROVIDER", "anthropic").lower()
    if provider not in {"anthropic", "openai", "ollama"}:
        raise ValueError("AI_PROVIDER must be anthropic, openai, or ollama.")

    outbox_path = Path(value("OUTBOX_PATH", "inspection-outbox.sqlite3"))
    if not outbox_path.is_absolute():
        outbox_path = BASE_DIR / outbox_path

    settings = Settings(
        host=value("HOST", "0.0.0.0"),
        port=int(value("PORT", "8001")),
        device_code=value("DEVICE_CODE", "DEVICE-001"),
        device_shared_token=value("DEVICE_SHARED_TOKEN"),
        max_image_bytes=int(value("MAX_IMAGE_BYTES", "5242880")),
        ai_provider=provider,
        ai_timeout_seconds=int(value("AI_TIMEOUT_SECONDS", "120")),
        anthropic_api_key=value("ANTHROPIC_API_KEY"),
        anthropic_model=value("ANTHROPIC_MODEL", "claude-sonnet-4-5"),
        openai_api_key=value("OPENAI_API_KEY"),
        openai_model=value("OPENAI_MODEL", "gpt-4o-mini"),
        ollama_base_url=value("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/"),
        ollama_model=value("OLLAMA_MODEL", "qwen2.5vl:7b"),
        dashboard_api_url=value(
            "DASHBOARD_API_URL",
            "http://127.0.0.1:8080/api/v1/inspections/results",
        ),
        dashboard_api_token=value("DASHBOARD_API_TOKEN"),
        dashboard_timeout_seconds=int(value("DASHBOARD_TIMEOUT_SECONDS", "30")),
        outbox_path=outbox_path,
    )

    if not settings.device_shared_token:
        raise ValueError("Set DEVICE_SHARED_TOKEN in integrations/local-ai-server/.env.")
    if not settings.device_code:
        raise ValueError("DEVICE_CODE cannot be empty.")
    if settings.max_image_bytes <= 0:
        raise ValueError("MAX_IMAGE_BYTES must be positive.")
    if settings.ai_timeout_seconds <= 0 or settings.dashboard_timeout_seconds <= 0:
        raise ValueError("AI and dashboard timeout values must be positive.")
    if provider == "anthropic" and not settings.anthropic_api_key:
        raise ValueError("Set ANTHROPIC_API_KEY or select another AI_PROVIDER.")
    if provider == "openai" and not settings.openai_api_key:
        raise ValueError("Set OPENAI_API_KEY or select another AI_PROVIDER.")
    if not settings.dashboard_api_token:
        raise ValueError("Set DASHBOARD_API_TOKEN in integrations/local-ai-server/.env.")

    return settings
