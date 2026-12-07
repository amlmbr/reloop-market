"""Journaux structurés JSON sur la sortie standard (jamais de jeton, de mot de passe ni de texte utilisateur)."""
from __future__ import annotations

import json
import logging
import sys


class JsonFormatter(logging.Formatter):
    EXTRA = ("event", "sub", "correlation_id", "path", "status", "duration_ms", "reason", "provider", "task_id")

    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"), "level": record.levelname, "logger": record.name, "message": record.getMessage()}
        out.update({k: getattr(record, k) for k in self.EXTRA if hasattr(record, k)})
        return json.dumps(out, ensure_ascii=False, default=str)


def configure_logging() -> None:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(logging.INFO)
