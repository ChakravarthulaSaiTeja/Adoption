"""WhatsApp Business API credentials.

Environment variables WHATSAPP_PHONE_NUMBER_ID / WHATSAPP_ACCESS_TOKEN (e.g. set in Vercel)
win when present. Otherwise credentials entered in Settings are stored in the database,
encrypted with a key derived from the app's secret key — never in plain text.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os

from cryptography.fernet import Fernet, InvalidToken

from marksapp.appsecret import secret_key

_KEY = "secrets_enc"
_ENV = {"phone_number_id": "WHATSAPP_PHONE_NUMBER_ID", "access_token": "WHATSAPP_ACCESS_TOKEN"}


def _fernet() -> Fernet:
    digest = hashlib.sha256((secret_key() + "|whatsapp-credentials").encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _stored(conn) -> dict:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (_KEY,)).fetchone()
    if row is None:
        return {}
    try:
        return json.loads(_fernet().decrypt(json.loads(row["value"]).encode()).decode())
    except (InvalidToken, ValueError, TypeError):
        return {}  # the secret key changed: saved credentials can no longer be read


def load_secrets(conn) -> dict:
    s = _stored(conn)
    for field, env in _ENV.items():
        if os.environ.get(env):
            s[field] = os.environ[env]
    return s


def save_secrets(conn, d: dict) -> None:
    token = _fernet().encrypt(json.dumps(d).encode()).decode()
    with conn:
        conn.execute("INSERT INTO settings(key, value) VALUES (?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (_KEY, json.dumps(token)))
