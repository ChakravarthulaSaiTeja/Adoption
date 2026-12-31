"""Approve: every student's exact message, approved before anything is sent."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from marksapp.messages import message_settings, render_message
from marksapp.outbox import approve, drop_stale_approvals, get_outbox, skip
from marksapp.phones import pretty_phone
from marksapp.results import build_results
from marksapp.rounds import LOCKING_STATES, list_rounds
from marksapp.web.deps import get_db
from marksapp.web.render import back, flash, render
from marksapp.web.security import require_owner

router = APIRouter(dependencies=[Depends(require_owner)])
COLOURS = {"ready": "green", "review": "amber", "blocked": "red", "approved": "blue", "sent": "green",
           "accepted": "green", "failed": "red", "unknown": "amber", "skipped": "grey", "sending": "blue"}


def status_key(s, rec) -> str:
    if rec is not None:
        return rec.status
    return "ready" if s.status == "ready" else ("blocked" if s.blocking else "review")


def _round(conn, rid):
    rounds = list_rounds(conn)
    return (next((r for r in rounds if r["id"] == rid), rounds[0]) if rounds else None), rounds


@router.get("/preview", response_class=HTMLResponse)
def preview(request: Request, round: int | None = None, conn=Depends(get_db)):
    rnd, rounds = _round(conn, round)
    if rnd is None:
        return render(request, "preview.html", active="preview", rnd=None)
    dropped = drop_stale_approvals(conn, rnd["id"])
    rr = build_results(conn, rnd["id"])
    out = get_outbox(conn, rnd["id"])
    items = [(s, status_key(s, out.get(s.student_id))) for s in rr.students]
    ready = [s for s in rr.students if s.status == "ready" and s.student_id not in out]
    return render(request, "preview.html", active="preview", rnd=rnd, rounds=rounds, items=items,
                  ready_count=len(ready), dropped=dropped, colours=COLOURS)


@router.post("/preview/approve-ready")
async def approve_ready(request: Request, conn=Depends(get_db)):
    form = await request.form()
    rid = int(form.get("round"))
    rr = build_results(conn, rid)
    out = get_outbox(conn, rid)
    done = approve(conn, rid, [s for s in rr.students if s.status == "ready" and s.student_id not in out],
                   message_settings(conn))
    flash(request, "ok", f"Approved {len(done)} messages. Next: Send.")
    return back(f"/preview?round={rid}")


def _student(conn, rid, sid):
    return next((s for s in build_results(conn, rid).students if s.student_id == sid), None)


@router.get("/preview/{rid}/student/{sid}", response_class=HTMLResponse)
def student(request: Request, rid: int, sid: int, conn=Depends(get_db)):
    drop_stale_approvals(conn, rid)
    s = _student(conn, rid, sid)
    if s is None:
        return back(f"/preview?round={rid}")
    rec = get_outbox(conn, rid).get(sid)
    return render(request, "preview_student.html", active="preview", rid=rid, s=s, rec=rec,
                  body=render_message(s, message_settings(conn)), phone=pretty_phone(s.phone or ""),
                  key=status_key(s, rec), colours=COLOURS, locked=rec is not None and rec.status in LOCKING_STATES)


@router.post("/preview/{rid}/student/{sid}/approve")
def approve_one(request: Request, rid: int, sid: int, conn=Depends(get_db)):
    s = _student(conn, rid, sid)
    if s is None or s.blocking:
        flash(request, "error", "Fix the problems shown in red first (on Needs attention or Contacts).")
        return back(f"/preview/{rid}/student/{sid}")
    done = approve(conn, rid, [s], message_settings(conn), allow_review=s.status != "ready")
    flash(request, "ok" if done else "warn", "Approved." if done else "This message can't be approved now.")
    return back(f"/preview?round={rid}")


@router.post("/preview/{rid}/student/{sid}/skip")
def skip_one(request: Request, rid: int, sid: int, conn=Depends(get_db)):
    skip(conn, rid, [sid])
    flash(request, "ok", "Skipped.")
    return back(f"/preview?round={rid}")
