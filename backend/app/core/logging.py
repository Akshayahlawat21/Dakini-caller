"""Structured JSON logging with request correlation IDs and secret redaction."""

from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
from typing import Any

from app.security.encryption import redact_mapping

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")

_REDACTED_PATTERNS = (
    "password",
    "secret",
    "token",
    "apikey",
    "api_key",
    "authorization",
    "encrypted_",
)


class SecretRedactionFilter(logging.Filter):
    """Scrubs sensitive fields or Bearer tokens from structured log attributes."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = str(record.getMessage())
        if "Bearer " in msg:
            parts = msg.split("Bearer ")
            record.msg = parts[0] + "Bearer [REDACTED]"
            record.args = ()
        extra = getattr(record, "extra_data", None)
        if isinstance(extra, dict):
            record.extra_data = redact_mapping(extra)
        return True


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line JSON for observability."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": request_id_ctx.get(),
            "message": record.getMessage(),
        }
        extra = getattr(record, "extra_data", None)
        if isinstance(extra, dict):
            payload["context"] = redact_mapping(extra)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root and uvicorn loggers to emit redacted structured JSON."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    handler.addFilter(SecretRedactionFilter())
    root.handlers.clear()
    root.addHandler(handler)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(name)
        uv_logger.handlers.clear()
        uv_logger.propagate = True
