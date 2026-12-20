"""Structured (key=value) logging for GameMix."""
from __future__ import annotations

import logging
import sys


class KeyValueFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        base = (
            f"ts={self.formatTime(record, '%H:%M:%S')}.{int(record.msecs):03d} "
            f"level={record.levelname} logger={record.name} "
            f"thread={record.threadName} msg=\"{record.getMessage()}\""
        )
        fields = getattr(record, "fields", None)
        if fields:
            base += " " + " ".join(f"{k}={v}" for k, v in fields.items())
        if record.exc_info:
            base += "\n" + self.formatException(record.exc_info)
        return base


def setup_logging(level: int = logging.INFO, log_file: str | None = None) -> None:
    handlers: list[logging.Handler] = []
    if sys.stdout is not None:  # pythonw / windowed exe has no console
        handlers.append(logging.StreamHandler(sys.stdout))
    if log_file:
        from logging.handlers import RotatingFileHandler
        from pathlib import Path

        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8"))
    for h in handlers:
        h.setFormatter(KeyValueFormatter())
    root = logging.getLogger()
    root.handlers[:] = handlers
    root.setLevel(level)
