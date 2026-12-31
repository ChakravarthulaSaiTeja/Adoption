"""The web app: FastAPI with server-rendered pages. `create_app()` is used by app.py."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.sessions import SessionMiddleware

from marksapp.appsecret import hosted, secret_key
from marksapp.web.security import LoginRequired, setup_problems

STATIC = Path(__file__).resolve().parents[2] / "public" / "static"
SECURITY_HEADERS = {
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


class GuardMiddleware(BaseHTTPMiddleware):
    """Security headers on every response; online, the setup page until setup is finished."""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if setup_problems() and not (path == "/setup" or path.startswith("/static/")):
            response = RedirectResponse("/setup", status_code=303)
        else:
            response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers[k] = v
        if not path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"  # pages hold private data
        return response


def create_app() -> FastAPI:
    from marksapp.web.routes import (attention, auth, contacts, home, preview, reports, rounds, send,
                                     settings)
    app = FastAPI(title="Marks to Parents", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SessionMiddleware, secret_key=secret_key(), session_cookie="marks_session",
                       max_age=12 * 3600, same_site="lax", https_only=hosted())
    app.add_middleware(GuardMiddleware)
    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")
    for module in (auth, home, contacts, rounds, attention, preview, send, reports, settings):
        app.include_router(module.router)

    @app.exception_handler(LoginRequired)
    async def _to_login(request: Request, exc: LoginRequired):
        target = request.url.path if request.method == "GET" else "/"
        return RedirectResponse(f"/login?next={quote(target)}", status_code=303)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        if exc.status_code in (403, 404):
            from marksapp.web.render import render
            text = exc.detail if exc.status_code == 403 else "That page doesn't exist."
            return render(request, "message.html", title="Something went wrong", text=text,
                          status_code=exc.status_code)
        return await http_exception_handler(request, exc)

    return app
