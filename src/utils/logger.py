"""Rotating file logger and thread-safe GUI status queue handler."""

from __future__ import annotations

import logging
import queue
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from src.utils.config import load_config


class GuiQueueHandler(logging.Handler):
    """Thread-safe logging handler that pushes formatted messages to a Queue for GUI status bars."""

    def __init__(self, target_queue: queue.Queue[str]) -> None:
        super().__init__()
        self._queue = target_queue

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            self._queue.put_nowait(msg)
        except Exception:
            self.handleError(record)


_STATUS_QUEUE: queue.Queue[str] = queue.Queue(maxsize=256)
_LOGGER_NAME = "personal_offline_accounting"


def get_status_queue() -> queue.Queue[str]:
    """Return the shared thread-safe queue for GUI status bar notifications."""
    return _STATUS_QUEUE


def setup_logger(
    log_path: Optional[Path] = None,
    level: Optional[str] = None,
    attach_gui_queue: bool = True,
) -> logging.Logger:
    """Configure and return the application rotating file logger."""
    logger = logging.getLogger(_LOGGER_NAME)
    if logger.handlers:
        return logger

    if log_path is None or level is None:
        cfg = load_config()
        resolved_path = log_path or cfg.log_path
        resolved_level_name = level or cfg.log_level
    else:
        resolved_path = log_path
        resolved_level_name = level

    resolved_path.parent.mkdir(parents=True, exist_ok=True)
    resolved_level = getattr(logging, resolved_level_name.upper(), logging.INFO)

    logger.setLevel(resolved_level)
    logger.propagate = False

    file_handler = RotatingFileHandler(
        resolved_path,
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler.setFormatter(file_formatter)
    logger.addHandler(file_handler)

    if attach_gui_queue:
        gui_handler = GuiQueueHandler(_STATUS_QUEUE)
        gui_handler.setLevel(logging.INFO)
        gui_handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(gui_handler)

    return logger


def get_logger() -> logging.Logger:
    """Return the configured application logger (initializing it if needed)."""
    logger = logging.getLogger(_LOGGER_NAME)
    if not logger.handlers:
        return setup_logger()
    return logger
