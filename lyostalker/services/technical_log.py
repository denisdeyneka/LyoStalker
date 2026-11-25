"""Rotating technical log for diagnostics and detailed exceptions."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from uuid import uuid4


class TechnicalLog:
    def __init__(self, project_dir: Path) -> None:
        self.logger = logging.getLogger("lyostalker.technical")
        self.logger.setLevel(logging.INFO)
        self.logger.propagate = False
        if not self.logger.handlers:
            handler = RotatingFileHandler(
                project_dir / "lyostalker.log",
                maxBytes=2_000_000,
                backupCount=3,
                encoding="utf-8",
            )
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            self.logger.addHandler(handler)

    def info(self, message: str) -> None:
        self.logger.info(message)

    def exception(self, message: str) -> None:
        self.logger.exception(message)

    def error(self, message: str, error: BaseException) -> str:
        reference = uuid4().hex
        self.logger.error(
            "[%s] %s: %s",
            reference,
            message,
            error,
            exc_info=(type(error), error, error.__traceback__),
        )
        return reference

    def close(self) -> None:
        for handler in tuple(self.logger.handlers):
            handler.flush()
            handler.close()
            self.logger.removeHandler(handler)
