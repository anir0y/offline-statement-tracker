"""Logging setup. File handler under data/ostt.log, console stays terse."""
from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path


_CONFIGURED = False


def setup(log_path: Path | None = None, *, level: int = logging.INFO) -> logging.Logger:
    global _CONFIGURED
    logger = logging.getLogger("ost")
    if _CONFIGURED:
        return logger

    logger.setLevel(level)
    logger.handlers.clear()

    fmt = logging.Formatter(
        fmt="%(asctime)s %(levelname)-7s %(name)s — %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if log_path:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(
            log_path, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        fh.setFormatter(fmt)
        logger.addHandler(fh)

    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    sh.setLevel(logging.WARNING)
    logger.addHandler(sh)

    logger.propagate = False
    _CONFIGURED = True
    return logger


def get(name: str = "ost") -> logging.Logger:
    return logging.getLogger(name)
