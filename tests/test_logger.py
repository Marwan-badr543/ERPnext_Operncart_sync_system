import logging

from app.utils import logger as logger_mod
from conftest import TEST_LOG_FILE


def test_log_file_redirected_for_tests():
    assert logger_mod._get_file_handler().baseFilename == TEST_LOG_FILE


def test_loggers_share_one_file_handler():
    a = logger_mod.get_logger("test.a")
    b = logger_mod.get_logger("test.b")
    fa = [h for h in a.handlers if isinstance(h, logging.FileHandler)]
    fb = [h for h in b.handlers if isinstance(h, logging.FileHandler)]
    assert fa[0] is fb[0]


def test_get_logger_does_not_duplicate_handlers():
    first = logger_mod.get_logger("test.c")
    count = len(first.handlers)
    assert len(logger_mod.get_logger("test.c").handlers) == count == 2
