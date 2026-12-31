"""Page rendering: Jinja2 templates with the layout, navigation, flash messages and CSRF token."""
from __future__ import annotations

from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from marksapp.web import format as fmt
from marksapp.web.security import csrf_token, is_logged_in

TEMPLATES = Path(__file__).resolve().parent / "templates"

# key, url, label, icon — the full list (sidebar on wide screens, "More" on the phone)
NAV = [
    ("home", "/", "Home", "home"),
    ("contacts", "/contacts", "Contacts", "users"),
    ("round", "/round", "New round", "upload"),
    ("attention", "/attention", "Needs attention", "alert"),
    ("preview", "/preview", "Approve", "check"),
    ("send", "/send", "Send", "send"),
    ("reports", "/reports", "Reports", "chart"),
    ("settings", "/settings", "Settings", "gear"),
]
TABS = ["home", "round", "preview", "send"]  # the phone's bottom bar, plus "More"

env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=select_autoescape(["html"]))
env.globals.update(
    bubble=lambda body: Markup(fmt.chat(body)),
    status_label=fmt.status_label,
    chip=lambda text, colour="grey": Markup(fmt.chip(text, colour)),
    whatsapp_link=lambda url, kind, label="Open in WhatsApp": Markup(fmt.whatsapp_link(url, kind, label)),
    NAV=NAV, TABS=TABS,
)


def flash(request: Request, kind: str, text: str) -> None:
    """A one-time message shown on the next page: kind is ok, info, warn or error."""
    request.session.setdefault("flash", [])
    request.session["flash"] = [*request.session["flash"], [kind, text]]


def render(request: Request, template: str, active: str = "", status_code: int = 200, **ctx) -> HTMLResponse:
    flashes = request.session.pop("flash", []) if "session" in request.scope else []
    html = env.get_template(template).render(
        request=request, csrf=csrf_token(request), flashes=flashes, active=active,
        logged_in=is_logged_in(request), **ctx)
    return HTMLResponse(html, status_code=status_code)


def back(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)
