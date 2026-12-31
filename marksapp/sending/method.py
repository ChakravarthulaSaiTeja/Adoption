"""Which way to send: the owner's rule.

If a WhatsApp Business API key is saved (Phone Number ID + access token), the app
sends through the API. If not, it uses the normal method: the owner's own WhatsApp.
"""
from __future__ import annotations

import sqlite3
from typing import Literal

from marksapp.secrets_store import load_secrets, save_secrets


def sending_method(conn: sqlite3.Connection) -> Literal["api", "phone"]:
    s = load_secrets(conn)
    return "api" if s.get("phone_number_id") and s.get("access_token") else "phone"


def remove_api_key(conn: sqlite3.Connection) -> None:
    from marksapp.secrets_store import _stored
    s = _stored(conn)  # only what was saved in Settings; environment variables are Vercel's to change
    s.pop("access_token", None)
    save_secrets(conn, s)


def round_shapes(conn: sqlite3.Connection) -> list[str]:
    """Every exam combination a round can have, in rule order: pairs first, then singles."""
    from marksapp.settings import get_setting
    types = [t for _, t in get_setting(conn, "exam_rules")]
    pairs = [f"{a}+{b}" for i, a in enumerate(types) for b in types[i + 1:]]
    return pairs + types
