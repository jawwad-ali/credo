"""Structured JSON logging.

Production systems ship logs to aggregators (CloudWatch, etc.) that parse JSON
far better than free-form text. Every line is one JSON object with a timestamp,
level, logger name, message, and — when inside a request — the correlation ID,
so all logs for one request can be grouped.
"""

import json
import logging
from datetime import UTC, datetime
from typing import Any

from app.core.correlation import get_correlation_id

# LogRecord attributes that are always present; anything NOT in here that a
# caller attaches via `logger.info(..., extra={...})` is treated as a custom
# field and included in the JSON output.
_RESERVED_ATTRS = frozenset(
    logging.makeLogRecord({}).__dict__.keys() | {"message", "asctime"},
)


class JsonFormatter(logging.Formatter):
    """Render a LogRecord as a single-line JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        correlation_id = get_correlation_id()
        if correlation_id is not None:
            payload["correlation_id"] = correlation_id

        # Include any custom fields passed via `extra=`.
        for key, value in record.__dict__.items():
            if key not in _RESERVED_ATTRS and not key.startswith("_"):
                payload[key] = value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str)


def configure_logging(level: str) -> None:
    """Install the JSON formatter on the root logger.

    Replaces existing handlers so we emit exactly one structured line per log
    call (no duplicate/plain-text handlers left over from library defaults).
    """
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
