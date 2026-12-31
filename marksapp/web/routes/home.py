"""Home (the round's five steps) and the phone's "More" page."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from marksapp.steps import round_steps
from marksapp.web.deps import get_db
from marksapp.web.render import render
from marksapp.web.security import require_owner

router = APIRouter(dependencies=[Depends(require_owner)])

STEP_URLS = {"contacts": "/contacts", "round": "/round", "attention": "/attention", "preview": "/preview",
             "send": "/send"}


@router.get("/", response_class=HTMLResponse)
def home(request: Request, conn=Depends(get_db)):
    rnd, steps = round_steps(conn)
    next_step = next((s for s in steps if not s.done), None)
    return render(request, "home.html", active="home", rnd=rnd, steps=steps, next_step=next_step,
                  urls=STEP_URLS)


@router.get("/more", response_class=HTMLResponse)
def more(request: Request):
    return render(request, "more.html", active="more")
