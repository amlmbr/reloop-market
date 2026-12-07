"""Journaux structurés JSON sur la sortie standard (jamais de jeton ni de mot de passe)."""
from __future__ import annotations

import json
import logging
import sys


class JsonFormatter(logging.Formatter):
    EXTRA = ("event", "sub", "user", "correlation_id", "path", "status", "duration_ms", "reason")

    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"), "level": record.levelname, "logger": record.name, "message": record.getMessage()}
        out.update({k: getattr(record, k) for k in self.EXTRA if hasattr(record, k)})
        return json.dumps(out, ensure_ascii=False, default=str)


def configure_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)
