"""The app's secret key: signs login sessions and encrypts saved API credentials.

Online it must come from the SECRET_KEY environment variable (set in Vercel). On a
Mac it is generated once and kept in a private file in the data folder.
"""
from __future__ import annotations

import os
import secrets as _secrets

from marksapp.db import data_dir


_process_key = _secrets.token_urlsafe(48)


def hosted() -> bool:
    """Running on Vercel (or another host that sets VERCEL)."""
    return bool(os.environ.get("VERCEL"))


def secret_key() -> str:
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    if hosted():
        # Online without SECRET_KEY the app only shows its setup page; a throwaway key is enough
        # for that, and nothing can be written to Vercel's read-only disk anyway.
        return _process_key
    path = data_dir() / "secret_key"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    key = _secrets.token_urlsafe(48)
    if os.name == "posix":
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(key)
    else:
        path.write_text(key, encoding="utf-8")
    return key
