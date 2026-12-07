import logging
import os
from logging.handlers import RotatingFileHandler

_formatter = logging.Formatter(
    "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)

# One shared file handler for every logger: several handlers rotating the
# same file would conflict with each other.
_file_handler = None


def _get_file_handler():
    global _file_handler
    if _file_handler is None:
        os.makedirs("logs", exist_ok=True)
        _file_handler = RotatingFileHandler(
            "logs/logger.log",
            maxBytes=10 * 1024 * 1024,  # rotate at 10 MB
            backupCount=5,              # keep logger.log.1 ... logger.log.5
            encoding="utf-8",
        )
        _file_handler.setFormatter(_formatter)
    return _file_handler


def get_logger(name):

    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)

    if not logger.handlers:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(_formatter)

        logger.addHandler(_get_file_handler())
        logger.addHandler(console_handler)

    return logger
