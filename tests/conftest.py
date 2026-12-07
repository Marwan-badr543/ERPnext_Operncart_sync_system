"""
Shared test fixtures.

Environment variables are set *before* any project module is imported because
`app.config.settings` instantiates `EnvSettings()` at import time.
No real network, database or Telegram calls are made by the test-suite.
"""
import os
import socket
import sys
import tempfile

# ── Safety net ───────────────────────────────────────────────────────────────
# Tests must NEVER reach the real ERPNext / OpenCart / Telegram servers.
# Any attempt to open a real network connection fails immediately.
class NetworkBlockedError(RuntimeError):
    pass


def _blocked(*args, **kwargs):
    raise NetworkBlockedError("Real network access is disabled during tests")


socket.socket.connect = _blocked
socket.socket.connect_ex = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked

TEST_ENV = {
    "API_SECRET_KEY": "test-secret-key",
    "ERP_BASE_URL": "https://erp.test/api/resource",
    "ERP_API_KEY": "erp-key",
    "ERP_API_SECRET": "erp-secret",
    "BRIDGE_URL": "https://shop.test/db_bridge.php",
    "SECRET": "bridge-secret",
    "DB_PREFIX": "oc_",
    "TELEGRAM_API_ID": "12345",
    "TELEGRAM_API_HASH": "hash",
    "TELEGRAM_PHONE_NUMBER": "+10000000000",
    "TELEGRAM_SESSION_NAME": "test_session",
    "TELEGRAM_RECEIPT_EMAIL": "me",
}
for _k, _v in TEST_ENV.items():
    os.environ[_k] = _v

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Send the project log to a temp file so the real log is never touched
# (the file handler is created lazily, so this runs before any log is written).
# Load app/utils/logger.py on its own first: importing it normally would run
# app/utils/__init__.py, whose imports start logging before we can redirect it.
import importlib.util  # noqa: E402
import logging  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "app.utils.logger", os.path.join(PROJECT_ROOT, "app", "utils", "logger.py")
)
_project_logger = importlib.util.module_from_spec(_spec)
sys.modules["app.utils.logger"] = _project_logger
_spec.loader.exec_module(_project_logger)

TEST_LOG_FILE = os.path.join(tempfile.mkdtemp(prefix="sync_tests_"), "logger.log")
_project_logger._file_handler = logging.FileHandler(TEST_LOG_FILE, encoding="utf-8")
_project_logger._file_handler.setFormatter(_project_logger._formatter)

# The project root contains an __init__.py that imports initiate_sync.py, and
# initiate_sync.py starts a REAL bulk sync (asyncio.run(main())) on import.
# Pytest collects the project root as a package and would import that file, so
# register an inert placeholder module under the package name beforehand.
import types  # noqa: E402

_root_pkg_name = os.path.basename(PROJECT_ROOT)
_root_pkg = types.ModuleType(_root_pkg_name)
_root_pkg.__file__ = os.path.join(PROJECT_ROOT, "__init__.py")
_root_pkg.__path__ = [PROJECT_ROOT]
sys.modules.setdefault(_root_pkg_name, _root_pkg)

import pytest  # noqa: E402


def sql_response(data=None, insert_id=None):
    data = data or []
    sql_data = {"data": data, "count": len(data)}
    if insert_id is not None:
        sql_data["insert_id"] = insert_id
    return {"status": 200, "sql_data": sql_data}


class FakeDB:
    """Records SQL queries and returns programmable bridge responses."""

    def __init__(self):
        self.queries = []
        self.rules = []  # list of (substring, response or callable)
        self.fail_on = None

    def on(self, substring, data=None, count=None, insert_id=None):
        data = data or []
        sql_data = {"data": data, "count": len(data) if count is None else count}
        if insert_id is not None:
            sql_data["insert_id"] = insert_id
        self.rules.append((substring, {"status": 200, "sql_data": sql_data}))
        return self

    def on_call(self, substring, func):
        """Register a callable(query) -> response for dynamic responses."""
        self.rules.append((substring, func))
        return self

    async def __call__(self, query):
        query = " ".join(query.split())  # normalise whitespace
        self.queries.append(query)
        if self.fail_on and self.fail_on in query:
            raise RuntimeError(f"simulated SQL failure on {self.fail_on}")
        for substring, response in self.rules:
            if substring in query:
                return response(query) if callable(response) else response
        return {"status": 200, "sql_data": {"data": [], "count": 0, "insert_id": 0}}

    def find(self, substring):
        return [q for q in self.queries if substring in q]


class TelegramSpy:
    def __init__(self):
        self.messages = []

    async def __call__(self, message):
        self.messages.append(message)


SQL_MODULES = [
    "app.utils.db_utils",
    "app.services.opencart_services.category_addition",
    "app.services.opencart_services.category_updating",
    "app.services.opencart_services.option_addition",
    "app.services.opencart_services.product_addition",
    "app.services.opencart_services.prodcut_updating",
    "app.services.opencart_services.product_deleting",
    "sync_prices.sync_prices",
]

TELEGRAM_MODULES = [
    "app.services.opencart_services.category_updating",
    "app.services.opencart_services.product_addition",
    "app.services.opencart_services.prodcut_updating",
    "app.services.opencart_services.product_deleting",
    "app.controller.endpoints",
]


@pytest.fixture
def fake_db(monkeypatch):
    import importlib

    db = FakeDB()
    for name in SQL_MODULES:
        monkeypatch.setattr(importlib.import_module(name), "sql_query", db)
    return db


@pytest.fixture(autouse=True)
def telegram(monkeypatch):
    import importlib

    spy = TelegramSpy()
    for name in TELEGRAM_MODULES:
        monkeypatch.setattr(importlib.import_module(name), "send_telegram_message", spy)
    return spy


class FakeItem:
    """Stand-in for app.services.ERPNext_services.item_service.Item."""

    def __init__(self, category="JVC", prices=None, qty=5):
        self.category = category
        self.prices = prices or {}
        self.qty = qty
        self.price_calls = []

    async def get_item_category(self, item_code):
        return self.category

    async def get_item_price(self, item_code):
        self.price_calls.append(item_code)
        return self.prices.get(item_code, 100.0)

    async def get_available_qty(self, item_code):
        return self.qty


@pytest.fixture
def fake_item():
    return FakeItem()
