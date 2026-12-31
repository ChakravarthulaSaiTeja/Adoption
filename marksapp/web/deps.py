"""Shared request dependencies: one database connection per request."""
from __future__ import annotations

from collections.abc import Iterator

from marksapp.db import connect


def get_db() -> Iterator:
    conn = connect(check_same_thread=False)  # opened and used on different worker threads; never shared
    try:
        yield conn
    finally:
        conn.close()
