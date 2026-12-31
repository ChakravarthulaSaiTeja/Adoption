"""New round: start a round, upload a marks file, review what was read, add it."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from marksapp.examnames import ExamName
from marksapp.readers.grid import file_hash
from marksapp.readers.marks_layout import OPTIONAL, REQUIRED
from marksapp.rounds import (RoundLocked, add_exam, create_round, list_exams, list_rounds, remove_exam,
                             round_locked, round_warnings, save_layout)
from marksapp.settings import get_setting
from marksapp.uploads import (FIELD_LABELS, _first_nonempty_row, column_map_problems, delete_pending, get_pending,
                              prepare_upload, purge_pending, save_pending, upload_warnings)
from marksapp.web.deps import get_db
from marksapp.web.render import back, flash, render
from marksapp.web.security import require_owner

router = APIRouter(dependencies=[Depends(require_owner)])
FIELDS = list(REQUIRED + OPTIONAL)


def _open_rounds(conn):
    return [r for r in list_rounds(conn) if not round_locked(conn, r["id"])]


@router.get("/round", response_class=HTMLResponse)
def round_page(request: Request, round: int | None = None, conn=Depends(get_db)):
    rounds = list_rounds(conn)
    open_ = _open_rounds(conn)
    current = next((r for r in rounds if r["id"] == round), None) if round else (open_[0] if open_ else None)
    exams = list_exams(conn, current["id"]) if current else []
    return render(request, "round.html", active="round", current=current, open_rounds=open_, exams=exams,
                  locked=bool(current) and round_locked(conn, current["id"]),
                  warnings=round_warnings(conn, current["id"]) if current else [],
                  default_label=f"Round of {date.today():%d-%b-%Y}")


@router.post("/round/start")
async def round_start(request: Request, conn=Depends(get_db)):
    form = await request.form()
    rid = create_round(conn, str(form.get("label") or "").strip() or f"Round of {date.today():%d-%b-%Y}")
    return back(f"/round?round={rid}")


@router.post("/round/{rid}/upload")
async def round_upload(request: Request, rid: int, conn=Depends(get_db)):
    form = await request.form()
    up = form.get("file")
    if up is None or not getattr(up, "filename", ""):
        flash(request, "error", "Choose a file first.")
        return back(f"/round?round={rid}")
    if round_locked(conn, rid):
        flash(request, "error", "Messages from this round have already been sent. Start a new round for this file.")
        return back(f"/round?round={rid}")
    purge_pending(conn)
    pid = save_pending(conn, "marks", up.filename, await up.read())
    return back(f"/round/{rid}/review/{pid}")


def _manual(params) -> tuple[dict | None, int | None]:
    """Columns chosen by hand, from the review form (f_<field>=column, hr=header row, 1-based)."""
    if str(params.get("manual") or "") != "1":
        return None, None
    cmap = {}
    for f in FIELDS:
        v = str(params.get(f"f_{f}") or "")
        if v.isdigit():
            cmap[f] = int(v)
    hr = str(params.get("hr") or "")
    return cmap, (int(hr) - 1 if hr.isdigit() and int(hr) > 0 else None)


def _review(conn, pid, params):
    pending = get_pending(conn, pid)
    if pending is None or pending[0] != "marks":
        return None
    _, filename, data = pending
    cmap, hr = _manual(params)
    problems = column_map_problems(cmap) if cmap is not None else []
    if cmap is not None and not problems:
        preview = prepare_upload(conn, data, filename, cmap, hr)
    else:
        preview = prepare_upload(conn, data, filename, None)
    grid = preview.grid or []
    width = max((len(r) for r in grid), default=0)
    header_row = hr if hr is not None else (preview.parsed.header_row if preview.parsed and
                                             preview.parsed.header_row >= 0 else _first_nonempty_row(grid))
    headers = grid[header_row] if grid and 0 <= header_row < len(grid) else []
    columns = [(c, f"{headers[c]} (column {c + 1})" if c < len(headers) and headers[c] else f"Column {c + 1}")
               for c in range(width)]
    chosen = cmap if cmap is not None else (preview.parsed.column_map if preview.parsed else {})
    return dict(filename=filename, data=data, preview=preview, manual=cmap is not None, problems=problems,
                cmap=chosen, header_row=header_row, columns=columns, rows_in_file=len(grid))


@router.get("/round/{rid}/review/{pid}", response_class=HTMLResponse)
def round_review(request: Request, rid: int, pid: int, conn=Depends(get_db)):
    st = _review(conn, pid, request.query_params)
    if st is None:
        flash(request, "warn", "That upload has expired. Upload the file again.")
        return back(f"/round?round={rid}")
    p = st["preview"].parsed
    ready = p is not None and not p.missing_fields and not st["problems"]
    types = [t for _, t in get_setting(conn, "exam_rules")]
    return render(request, "round_review.html", active="round", rid=rid, pid=pid, st=st, p=p, ready=ready,
                  types=types, name=st["preview"].name, labels=FIELD_LABELS, fields=FIELDS,
                  warnings=upload_warnings(p, st["preview"].via_ocr) if p else [])


@router.post("/round/{rid}/review/{pid}/add")
async def round_add(request: Request, rid: int, pid: int, conn=Depends(get_db)):
    form = await request.form()
    st = _review(conn, pid, form)
    if st is None:
        flash(request, "warn", "That upload has expired. Upload the file again.")
        return back(f"/round?round={rid}")
    p, preview = st["preview"].parsed, st["preview"]
    if p is None or p.missing_fields or st["problems"]:
        flash(request, "error", "Choose the columns first.")
        return back(f"/round/{rid}/review/{pid}")
    replace_id = None
    if preview.duplicate is not None:
        if form.get("replace") != "1":
            flash(request, "error", "This file looks already imported. Tick “Replace the earlier import” to use it.")
            return back(f"/round/{rid}/review/{pid}")
        replace_id = preview.duplicate["id"]
    types = [t for _, t in get_setting(conn, "exam_rules")]
    exam_type = str(form.get("exam_type") or "").strip()
    if exam_type == "Other":
        exam_type = str(form.get("exam_other") or "").strip() or "Exam"
    number_text = str(form.get("exam_number") or "").strip()
    number = int(number_text) if number_text.isdigit() and int(number_text) > 0 else None
    default = f"{exam_type} - {number}" if number else exam_type
    name = ExamName(exam_type, number, str(form.get("display") or "").strip() or default,
                    types.index(exam_type) if exam_type in types else len(types))
    try:
        add_exam(conn, rid, p, name, st["filename"], file_hash(st["data"]), via_ocr=preview.via_ocr,
                 replace_exam_id=replace_id)
    except RoundLocked:
        flash(request, "error", "Messages from this round have already been sent. Start a new round for this file.")
        return back(f"/round?round={rid}")
    if st["manual"]:
        save_layout(conn, p.header_signature, {k: v for k, v in st["cmap"].items() if v is not None})
    delete_pending(conn, pid)
    flash(request, "ok", f"Added {name.display}: {len(p.rows)} students.")
    return back(f"/round?round={rid}")


@router.post("/round/exam/{eid}/remove")
def exam_remove(request: Request, eid: int, conn=Depends(get_db)):
    row = conn.execute("SELECT round_id, display_name FROM exams WHERE id = ?", (eid,)).fetchone()
    if row is None:
        return back("/round")
    try:
        remove_exam(conn, eid)
    except RoundLocked:
        flash(request, "error", "Messages from this round have already been sent, so its files can't change.")
    else:
        flash(request, "ok", f"Removed {row['display_name']}.")
    return back(f"/round?round={row['round_id']}")
