"""Application logging configuration.

The desktop application keeps diagnostic logs beside its database.  Normal
request and task progress is intentionally left out of this file because it is
already visible in the task center.
"""

import logging
import traceback
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path


LOGGER_NAME = "drama_workflow"


class DiagnosticFormatter(logging.Formatter):
    def formatException(self, exc_info):
        # Exception text can contain provider URLs, credentials, or payloads.
        frames = traceback.extract_tb(exc_info[2])
        locations = [f"  {frame.filename}:{frame.lineno} in {frame.name}" for frame in frames]
        return "\n".join([*locations, exc_info[0].__name__])


def configure_logging(data_path: Path) -> logging.Logger:
    """Configure warning and error logging for one application data directory."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.WARNING)
    logger.propagate = False

    log_dir = data_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "app.log"

    target = str(log_file.resolve())
    for handler in list(logger.handlers):
        if getattr(handler, "baseFilename", None) == target:
            return logger
        logger.removeHandler(handler)
        handler.close()

    handler = TimedRotatingFileHandler(
        log_file,
        when="midnight",
        backupCount=14,
        encoding="utf-8",
    )
    handler.setLevel(logging.WARNING)
    handler.setFormatter(DiagnosticFormatter(
        "%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    logger.addHandler(handler)
    return logger


def close_logging(data_path: Path) -> None:
    """Close handlers owned by a stopped application instance."""
    logger = logging.getLogger(LOGGER_NAME)
    target = str((data_path / "logs" / "app.log").resolve())
    for handler in list(logger.handlers):
        if getattr(handler, "baseFilename", None) == target:
            logger.removeHandler(handler)
            handler.close()


def get_logger(name: str | None = None) -> logging.Logger:
    """Return an application logger without changing its configuration."""
    return logging.getLogger(f"{LOGGER_NAME}.{name}" if name else LOGGER_NAME)
