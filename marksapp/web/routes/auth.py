"""Login, first-run password, logout and the online setup page."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from marksapp import auth
from marksapp.web.deps import get_db
from marksapp.web.render import back, render
from marksapp.web.security import (clear_failures, is_logged_in, log_in, login_locked, record_failure,
                                   require_owner, setup_problems, verify_csrf)

router = APIRouter()


def _safe_next(target: str | None) -> str:
    return target if target and target.startswith("/") and not target.startswith("//") else "/"


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/", conn=Depends(get_db)):
    if is_logged_in(request):
        return back(_safe_next(next))
    return render(request, "login.html", first_run=not auth.password_is_set(conn),
                  locked=login_locked(conn), next=_safe_next(next))


@router.post("/login", response_class=HTMLResponse)
async def login_submit(request: Request, conn=Depends(get_db)):
    await verify_csrf(request)
    form = await request.form()
    password = str(form.get("password") or "")
    target = _safe_next(str(form.get("next") or "/"))
    first_run = not auth.password_is_set(conn)
    page = lambda error: render(request, "login.html", first_run=first_run, locked=login_locked(conn),
                                next=target, error=error)
    if first_run:
        if password != str(form.get("password2") or ""):
            return page("The two passwords do not match.")
        try:
            auth.set_password(conn, password)
        except ValueError as e:
            return page(str(e))
        log_in(request)
        return back("/")
    if login_locked(conn):
        return page("Too many wrong passwords. Login is locked for 15 minutes.")
    if auth.check_login(conn, password):
        clear_failures(conn)
        log_in(request)
        return back(target)
    record_failure(conn)
    if login_locked(conn):
        return page("Too many wrong passwords. Login is locked for 15 minutes.")
    return page("Wrong password.")


@router.post("/logout", dependencies=[Depends(require_owner)])
def logout(request: Request):
    request.session.clear()
    return back("/login")


@router.get("/setup", response_class=HTMLResponse)
def setup(request: Request):
    problems = setup_problems()
    if not problems:
        return back("/")
    return render(request, "setup.html", problems=problems)
