import os

import pytest

# Set MARKSAPP_TEST_LIBSQL_URL (e.g. a local `turso dev` server) to run the whole suite against
# a real libSQL/Turso database instead of a SQLite file.
LIBSQL_URL = os.environ.get("MARKSAPP_TEST_LIBSQL_URL")


def pytest_configure(config):
    config.addinivalue_line("markers", "sqlite_only: needs the local SQLite file backend")


def pytest_collection_modifyitems(config, items):
    if LIBSQL_URL:
        skip = pytest.mark.skip(reason="SQLite-file-only test (running against libSQL)")
        for item in items:
            if "sqlite_only" in item.keywords:
                item.add_marker(skip)


def _wipe(c):
    tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' "
                                      "AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '_litestream%'")]
    first = ["messages", "sent_log", "marks", "unreadable_rows", "pending_uploads", "exams", "rounds"]
    ordered = [t for t in first if t in tables] + [t for t in tables if t not in first]
    with c:  # children before parents: the server enforces foreign keys
        for t in ordered:
            c.execute(f"DELETE FROM {t}")


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("MARKSAPP_DATA_DIR", str(tmp_path / "data"))
    if LIBSQL_URL:
        monkeypatch.setenv("TURSO_DATABASE_URL", LIBSQL_URL)
        monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    else:
        monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
        monkeypatch.delenv("LIBSQL_URL", raising=False)
    from marksapp.db import connect
    c = connect()
    if LIBSQL_URL:
        _wipe(c)
    yield c
    c.close()


@pytest.fixture
def marks_files(tmp_path):
    from tests.fixtures import builders
    return builders.write_all_marks_files(tmp_path / "files")


@pytest.fixture
def app_env(tmp_path, monkeypatch):
    """Point the Streamlit app at the same data folder the `conn` fixture uses."""
    monkeypatch.setenv("MARKSAPP_DATA_DIR", str(tmp_path / "data"))
    return tmp_path
