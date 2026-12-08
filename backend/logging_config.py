"""
Structured logging configuration — JSON format for production.
Replaces bare print() calls throughout the codebase.
"""

import logging
import logging.config
import os
import sys


def setup_logging(level: str = "INFO") -> None:
    """Configure structured JSON logging for production, readable format for dev."""
    log_level = os.getenv("LOG_LEVEL", level).upper()
    is_dev = log_level == "DEBUG" or os.getenv("APP_DEBUG", "").lower() == "true"

    formatter: logging.Formatter
    if is_dev:
        fmt = "%(asctime)s %(levelname)-8s [%(name)s] %(message)s"
        formatter = logging.Formatter(fmt, datefmt="%Y-%m-%d %H:%M:%S")
    else:
        try:
            import pythonjsonlogger.json
            formatter = pythonjsonlogger.json.JsonFormatter(
                "%(asctime)s %(levelname)s %(name)s %(message)s",
                rename_fields={"asctime": "timestamp", "levelname": "level"},
            )
        except ImportError:
            # Fallback if json logger not installed
            fmt = "%(asctime)s %(levelname)s [%(name)s] %(message)s"
            formatter = logging.Formatter(fmt, datefmt="%Y-%m-%dT%H:%M:%S")

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(log_level)
    root.addHandler(handler)

    # Quiet noisy third-party loggers
    for name in ("uvicorn.access", "httpx", "httpcore", "chromadb"):
        logging.getLogger(name).setLevel(logging.WARNING)

    logging.getLogger("uvicorn.error").setLevel(logging.ERROR)
