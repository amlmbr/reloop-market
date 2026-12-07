"""Journaux structurés JSON sur la sortie standard."""
from __future__ import annotations

import json
import logging
import sys


class JsonFormatter(logging.Formatter):
    """Logs structurés : jamais de mot de passe ni de jeton (seuls sub/username/action/correlation_id sont émis)."""
    EXTRA = ("event", "sub", "user", "action", "roles", "correlation_id", "product_id", "path", "status", "duration_ms", "reason")

    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"), "level": record.levelname, "logger": record.name,
               "message": record.getMessage()}
        out.update({k: getattr(record, k) for k in self.EXTRA if hasattr(record, k)})
        return json.dumps(out, ensure_ascii=False, default=str)


def configure_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)
