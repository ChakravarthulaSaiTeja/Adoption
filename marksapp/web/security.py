"""Login, sessions, CSRF protection, the login lock and the setup check."""
from __future__ import annotations

import hmac
import json
import os
import secrets
from datetime import datetime, timedelta

from fastapi import HTTPException, Request

from marksapp.appsecret import hosted
from marksapp.settings import get_setting
from marksapp.settings import _put as _put_setting

MAX_FAILURES = 5
LOCK_WINDOW = timedelta(minutes=15)


class LoginRequired(Exception):
    """Raised for any page or action that needs the owner to be logged in."""


def setup_problems() -> list[dict]:
    """What still has to be set up on Vercel before the app can run safely."""
    if not hosted():
        return []
    problems = []
    if not (os.environ.get("TURSO_DATABASE_URL") or os.environ.get("LIBSQL_URL")):
        problems.append({
            "title": "Connect a database",
            "how": "In Vercel, open this project → Storage → Create Database → Turso, and connect it to "
                   "this project. Vercel adds TURSO_DATABASE_URL and TURSO_AUTH_TOKEN by itself.",
        })
    if not os.environ.get("SECRET_KEY"):
        problems.append({
            "title": "Add a secret key",
            "how": "In Vercel, open this project → Settings → Environment Variables, add SECRET_KEY with "
                   "the value below, and save.",
            "value": secrets.token_urlsafe(48),
        })
    return problems


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


async def verify_csrf(request: Request) -> None:
    form = await request.form()
    sent = str(form.get("csrf") or "")
    expected = request.session.get("csrf") or ""
    if not expected or not hmac.compare_digest(sent, expected):
        raise HTTPException(status_code=403, detail="This form has expired. Go back, reload the page and try again.")


def is_logged_in(request: Request) -> bool:
    return request.session.get("user") == "owner"


async def require_owner(request: Request) -> None:
    """Every protected page and action: logged in first (else to the login page), then, for a
    form, the CSRF check."""
    if not is_logged_in(request):
        raise LoginRequired()
    if request.method == "POST":
        await verify_csrf(request)


def log_in(request: Request) -> None:
    request.session.clear()  # a fresh session after login
    request.session["user"] = "owner"
    request.session["csrf"] = secrets.token_urlsafe(32)


# --- login lock -------------------------------------------------------------------------

def _failures(conn) -> list[datetime]:
    raw = get_setting(conn, "login_failures") or []
    cutoff = datetime.now() - LOCK_WINDOW
    out = []
    for t in raw:
        try:
            when = datetime.fromisoformat(t)
        except (TypeError, ValueError):
            continue
        if when >= cutoff:
            out.append(when)
    return out


def login_locked(conn) -> bool:
    return len(_failures(conn)) >= MAX_FAILURES


def record_failure(conn) -> None:
    times = [t.isoformat(timespec="seconds") for t in _failures(conn)]
    times.append(datetime.now().isoformat(timespec="seconds"))
    _put_setting(conn, "login_failures", times[-20:])


def clear_failures(conn) -> None:
    _put_setting(conn, "login_failures", [])
