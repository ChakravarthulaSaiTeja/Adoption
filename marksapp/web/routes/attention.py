"""Needs attention: confirm who is who, settle name differences, fix marks and numbers, and see
every row that won't get a message."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from marksapp.contacts import list_students
from marksapp.names import similarity
from marksapp.results import build_results, edit_mark, set_total_choice
from marksapp.rounds import accept_name, confirm_links, ignore_ids, list_rounds, unignore_id
from marksapp.web.deps import get_db
from marksapp.web.render import back, flash, render
from marksapp.web.security import require_owner

router = APIRouter(dependencies=[Depends(require_owner)])

MARK_CODES = {"out_of_range", "subject_missing", "subject_absent", "total_over_max"}
CONTACT_CODES = {"no_phone", "inactive", "shared_phone", "foreign_phone"}
DUP_HINT = ("This ID appears more than once in the same file. Correct the file, then on New round upload "
            "it again and tick “Replace the earlier import”.")
OTHER_HINTS = {
    "absent": "If they really were absent, approve them on Approve after checking. If not, check the file: "
              "their row may be missing or their ID may be wrong.",
    "ocr": "Compare every mark with the scanned file before approving.",
}


def _round(conn, rid):
    rounds = list_rounds(conn)
    if not rounds:
        return None, rounds
    return next((r for r in rounds if r["id"] == rid), rounds[0]), rounds


@router.get("/attention", response_class=HTMLResponse)
def attention(request: Request, round: int | None = None, conn=Depends(get_db)):
    rnd, rounds = _round(conn, round)
    if rnd is None:
        return render(request, "attention.html", active="attention", rnd=None, rounds=[])
    rr = build_results(conn, rnd["id"])
    names = {s["id"]: s["name"] for s in list_students(conn, include_inactive=True)}
    by_id = {s.student_id: s for s in rr.students}
    to_fix = [s for s in rr.students if any(i.code in MARK_CODES | CONTACT_CODES | {"total_mismatch"}
                                            for i in s.issues)]
    others = []
    for s in rr.students:
        notes = [i for i in s.issues if i.code in OTHER_HINTS or (i.code == "match" and "differs" not in i.text)]
        if notes:
            hints = []
            for i in notes:
                h = DUP_HINT if "more than once" in i.text else OTHER_HINTS.get(i.code)
                if h and h not in hints:
                    hints.append(h)
            others.append((s, notes, hints))
    unlinked = [s for s in list_students(conn) if not s["stud_id"]]
    ready = sum(1 for s in rr.students if s.status == "ready")
    return render(request, "attention.html", active="attention", rnd=rnd, rounds=rounds, rr=rr, names=names,
                  by_id=by_id, to_fix=to_fix, others=others, unlinked=unlinked, ready=ready,
                  mark_codes=MARK_CODES, contact_codes=CONTACT_CODES, dup_hint=DUP_HINT, similarity=similarity)


def _rid(form) -> int:
    try:
        return int(form.get("round"))
    except (TypeError, ValueError):
        return 0


@router.post("/attention/links")
async def save_links(request: Request, conn=Depends(get_db)):
    form = await request.form()
    rid = _rid(form)
    rr = build_results(conn, rid)
    links, ignore = [], []
    for m in rr.links_to_confirm:
        choice = str(form.get(f"link_{m.stud_id}") or "")
        if m.status == "proposed" and choice == "yes":
            links.append((m.stud_id, m.student_id, m.names[0]))
        elif choice == "not_mine":
            ignore.append((m.stud_id, m.names[0]))
        elif choice.isdigit() and int(choice) in {c.student_id for c in m.candidates}:
            links.append((m.stud_id, int(choice), m.names[0]))
    try:
        confirm_links(conn, links)
    except ValueError as e:
        flash(request, "error", f"Nothing was saved: {e}")
        return back(f"/attention?round={rid}")
    ignore_ids(conn, ignore)
    flash(request, "ok", f"Saved {len(links)} links" + (f" and {len(ignore)} not-my-students." if ignore else "."))
    return back(f"/attention?round={rid}")


@router.post("/attention/accept-name")
async def accept(request: Request, conn=Depends(get_db)):
    form = await request.form()
    accept_name(conn, int(form.get("student_id")), str(form.get("name") or ""))
    flash(request, "ok", "Name accepted.")
    return back(f"/attention?round={_rid(form)}")


@router.post("/attention/total")
async def total(request: Request, conn=Depends(get_db)):
    form = await request.form()
    set_total_choice(conn, int(form.get("mark_row_id")), str(form.get("choice")))
    flash(request, "ok", "Total saved.")
    return back(f"/attention?round={_rid(form)}")


@router.post("/attention/marks")
async def marks(request: Request, conn=Depends(get_db)):
    form = await request.form()
    row_id = int(form.get("mark_row_id"))
    row = conn.execute("SELECT maths, physics, chemistry FROM marks WHERE id = ?", (row_id,)).fetchone()
    if row is not None:
        from marksapp.values import decode_mark
        for field in ("maths", "physics", "chemistry"):
            raw = str(form.get(field) or "").strip()
            if raw and raw != decode_mark(row[field]).display():
                edit_mark(conn, row_id, field, raw)
        flash(request, "ok", "Marks saved.")
    return back(f"/attention?round={_rid(form)}")


@router.post("/attention/ignore")
async def ignore(request: Request, conn=Depends(get_db)):
    form = await request.form()
    ignore_ids(conn, [(str(form.get("stud_id")), str(form.get("name") or ""))])
    flash(request, "ok", "Marked as not your student.")
    return back(f"/attention?round={_rid(form)}")


@router.post("/attention/unignore")
async def unignore(request: Request, conn=Depends(get_db)):
    form = await request.form()
    unignore_id(conn, str(form.get("stud_id")))
    return back(f"/attention?round={_rid(form)}")


@router.post("/attention/link")
async def link(request: Request, conn=Depends(get_db)):
    form = await request.form()
    rid = _rid(form)
    if form.get("confirm") != "yes":
        flash(request, "warn", "Tick the box to confirm it's the same student before linking.")
        return back(f"/attention?round={rid}")
    stud_id = str(form.get("stud_id"))
    rr = build_results(conn, rid)
    m = next((x for x in rr.not_found if x.stud_id == stud_id), None)
    try:
        confirm_links(conn, [(stud_id, int(form.get("student_id")), m.names[0] if m else "")])
    except (ValueError, TypeError) as e:
        flash(request, "error", str(e))
    else:
        flash(request, "ok", "Linked.")
    return back(f"/attention?round={rid}")
