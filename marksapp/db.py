"""Storage: a local SQLite file on the Mac, or a Turso (libSQL) database online.

Set TURSO_DATABASE_URL (and TURSO_AUTH_TOKEN) to use Turso; Vercel's Turso integration
sets both. The rest of the app sees the same sqlite3-style connection either way.
"""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS students (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL,
  phone TEXT, phone_raw TEXT, stud_id TEXT UNIQUE, name_in_marks TEXT, section TEXT,
  active INTEGER NOT NULL DEFAULT 1, notes TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS contact_imports (
  id INTEGER PRIMARY KEY, filename TEXT, file_hash TEXT, imported_at TEXT, row_count INTEGER);
CREATE TABLE IF NOT EXISTS ignored_ids (
  stud_id TEXT PRIMARY KEY, name_in_file TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS layouts (signature TEXT PRIMARY KEY, column_map TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rounds (id INTEGER PRIMARY KEY, label TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS exams (
  id INTEGER PRIMARY KEY, round_id INTEGER NOT NULL REFERENCES rounds(id) ON DELETE CASCADE,
  test_name TEXT, test_date TEXT, display_name TEXT NOT NULL, exam_type TEXT NOT NULL,
  exam_number INTEGER, sort_order INTEGER NOT NULL,
  max_maths REAL, max_physics REAL, max_chemistry REAL, max_total REAL,
  filename TEXT NOT NULL, file_hash TEXT NOT NULL, via_ocr INTEGER NOT NULL DEFAULT 0,
  imported_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS marks (
  id INTEGER PRIMARY KEY, exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
  row_no INTEGER NOT NULL, stud_id TEXT NOT NULL, name_in_file TEXT NOT NULL, section TEXT,
  maths TEXT NOT NULL, physics TEXT NOT NULL, chemistry TEXT NOT NULL, total_in_file TEXT NOT NULL,
  total_choice TEXT, edited INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS marks_stud_id ON marks(stud_id);
CREATE TABLE IF NOT EXISTS unreadable_rows (
  id INTEGER PRIMARY KEY, exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
  row_no INTEGER NOT NULL, raw_text TEXT NOT NULL, reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY, round_id INTEGER NOT NULL REFERENCES rounds(id),
  student_id INTEGER NOT NULL REFERENCES students(id), phone TEXT NOT NULL, body TEXT NOT NULL,
  body_hash TEXT NOT NULL, status TEXT NOT NULL, method TEXT, api_message_id TEXT, error TEXT,
  approved_at TEXT, sent_at TEXT, attempts INTEGER NOT NULL DEFAULT 0,
  UNIQUE(round_id, student_id));
CREATE TABLE IF NOT EXISTS sent_log (
  id INTEGER PRIMARY KEY, message_id INTEGER, round_id INTEGER NOT NULL, student_id INTEGER NOT NULL,
  phone TEXT NOT NULL, body TEXT NOT NULL, method TEXT, api_message_id TEXT, sent_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pending_uploads (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, filename TEXT NOT NULL, data BLOB NOT NULL,
  created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, action TEXT NOT NULL, details TEXT NOT NULL);
"""


def data_dir() -> Path:
    # Default: the data folder next to the app, whichever folder the app was started from.
    path = Path(os.environ.get("MARKSAPP_DATA_DIR") or APP_DIR / "data")
    path.mkdir(parents=True, exist_ok=True)
    return path


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def init_db(conn) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


class Row:
    """What sqlite3.Row gives the app: row["col"], row[0], keys(), tuple(row), dict(row)."""
    __slots__ = ("_keys", "_values", "_index")

    def __init__(self, keys, values):
        # Column names are matched without regard to case, as sqlite3.Row does (Turso can report
        # some names in capitals, e.g. ACTION).
        self._keys = tuple(k.lower() for k in keys)
        self._values = tuple(values)
        self._index = {k: i for i, k in enumerate(self._keys)}

    def __getitem__(self, key):
        if isinstance(key, str):
            return self._values[self._index[key.lower()]]
        return self._values[key]

    def keys(self):
        return list(self._keys)

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)

    def __eq__(self, other):
        if isinstance(other, Row):
            return self._keys == other._keys and self._values == other._values
        if isinstance(other, tuple):
            return self._values == other
        return NotImplemented

    def __repr__(self):
        return f"Row({dict(zip(self._keys, self._values))!r})"


class _RowCursor:
    def __init__(self, cur):
        self._cur = cur
        self._keys = [d[0] for d in (cur.description or ())]
        # libsql reports these for the whole connection at the time they are read, so take them now:
        # a later insert (e.g. the audit log in the same transaction) must not change them.
        self._rowcount = cur.rowcount
        self._lastrowid = cur.lastrowid

    @property
    def rowcount(self):
        return self._rowcount

    @property
    def lastrowid(self):
        return self._lastrowid

    @property
    def description(self):
        return self._cur.description

    def fetchone(self):
        r = self._cur.fetchone()
        return None if r is None else Row(self._keys, r)

    def fetchall(self):
        return [Row(self._keys, r) for r in self._cur.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())


class LibsqlConnection:
    """A libsql (Turso) connection that behaves like the sqlite3 one the engine was written for."""

    def __init__(self, raw):
        self._raw = raw

    def execute(self, sql, params=()):
        return _RowCursor(self._raw.execute(sql, tuple(params)))

    def executemany(self, sql, seq):
        rows = [tuple(p) for p in seq]
        if rows:
            self._raw.executemany(sql, rows)

    def executescript(self, script):
        self._raw.executescript(script)

    def commit(self):
        self._raw.commit()

    def rollback(self):
        self._raw.rollback()

    def close(self):
        try:
            self._raw.close()
        except Exception:
            pass

    @property
    def in_transaction(self):
        return bool(self._raw.in_transaction)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self._raw.commit()
        else:
            self._raw.rollback()
        return False


def _turso_url() -> str | None:
    return os.environ.get("TURSO_DATABASE_URL") or os.environ.get("LIBSQL_URL") or None


def using_turso() -> bool:
    return _turso_url() is not None


def _libsql_connect(url: str, auth_token: str = ""):
    import libsql
    return libsql.connect(url, auth_token=auth_token)


_initialised: set[str] = set()


def connect(path: str | Path | None = None, check_same_thread: bool = True):
    url = _turso_url() if path is None else None
    if url:
        token = os.environ.get("TURSO_AUTH_TOKEN") or os.environ.get("LIBSQL_AUTH_TOKEN") or ""
        conn = LibsqlConnection(_libsql_connect(url, auth_token=token))
        if url not in _initialised:  # create tables once per process, not on every request
            init_db(conn)
            _initialised.add(url)
        return conn
    db_path = Path(path) if path is not None else data_dir() / "marks.db"
    conn = sqlite3.connect(db_path, check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_db(conn)
    return conn
