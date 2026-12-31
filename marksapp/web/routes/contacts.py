"""Contacts: the student list, uploading a new contact list (review, then apply), shared and
foreign number confirmations, and adding or editing a student."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from marksapp.contacts import (add_student, apply_contact_diff, confirm_foreign_number, confirm_shared_number,
                               detect_contact_columns, diff_contacts, list_students, looks_like_missing_91,
                               parse_contacts, shared_number_groups, unconfirmed_foreign_numbers,
                               unconfirmed_shared_numbers, update_student)
from marksapp.phones import pretty_phone
from marksapp.readers.grid import NoTextInPdf, UnsupportedFile, file_hash, load_grid
from marksapp.readers.marks_layout import header_signature
from marksapp.rounds import get_contact_columns, save_contact_columns
from marksapp.settings import get_setting
from marksapp.uploads import delete_pending, get_pending, purge_pending, save_pending
from marksapp.web.deps import get_db
from marksapp.web.render import back, flash, render
from marksapp.web.security import require_owner

router = APIRouter(dependencies=[Depends(require_owner)])


@router.get("/contacts", response_class=HTMLResponse)
def contacts_page(request: Request, q: str = "", inactive: int = 0, conn=Depends(get_db)):
    students = [s for s in list_students(conn, include_inactive=bool(inactive))
                if q.strip().lower() in s["name"].lower()]
    foreign = [{"s": f, "missing_91": looks_like_missing_91(f["phone"])} for f in unconfirmed_foreign_numbers(conn)]
    return render(request, "contacts.html", active="contacts", students=students, q=q, inactive=inactive,
                  shared=unconfirmed_shared_numbers(conn), foreign=foreign, pretty=pretty_phone,
                  tip_name_line=bool(shared_number_groups(conn)) and not get_setting(conn, "message")["include_name"],
                  total=len(list_students(conn)))


@router.post("/contacts/upload")
async def contacts_upload(request: Request, conn=Depends(get_db)):
    form = await request.form()
    up = form.get("file")
    if up is None or not getattr(up, "filename", ""):
        flash(request, "error", "Choose a file first.")
        return back("/contacts")
    data = await up.read()
    try:
        if not load_grid(data, up.filename):
            raise UnsupportedFile("The file is empty.")
    except NoTextInPdf:
        flash(request, "error", "This PDF is a scanned image. Please upload the Excel file or a normal PDF.")
        return back("/contacts")
    except UnsupportedFile as e:
        flash(request, "error", str(e) if str(e) else "Unsupported file type.")
        return back("/contacts")
    except Exception:
        flash(request, "error", "That file couldn't be read. Is it an Excel, CSV or PDF file?")
        return back("/contacts")
    purge_pending(conn)
    pid = save_pending(conn, "contacts", up.filename, data)
    return back(f"/contacts/review/{pid}")


def _columns(grid, header_row):
    width = max(len(r) for r in grid)
    headers = grid[header_row] if header_row is not None else []
    return [(c, f"{headers[c]} (column {c + 1})" if c < len(headers) and headers[c] else f"Column {c + 1}")
            for c in range(width)]


def _review_state(conn, pid, name_col=None, phone_col=None, section_col=None):
    pending = get_pending(conn, pid)
    if pending is None or pending[0] != "contacts":
        return None
    _, filename, data = pending
    grid = load_grid(data, filename)
    header_row, d_name, d_phone, d_sec = detect_contact_columns(grid)
    signature = header_signature(grid[header_row]) if header_row is not None else None
    width = max(len(r) for r in grid)
    remembered = get_contact_columns(conn, signature) if signature else None
    if remembered and all(c is None or 0 <= c < width for c in remembered) and None not in remembered[:2]:
        d_name, d_phone, d_sec = remembered
    name_col = d_name if name_col is None else name_col
    phone_col = d_phone if phone_col is None else phone_col
    if name_col is None:
        name_col = 0
    if phone_col is None:
        phone_col = min(1, width - 1)
    section_col = d_sec if section_col is None else (None if section_col < 0 else section_col)
    rows = parse_contacts(grid, header_row, name_col, phone_col, section_col)
    return dict(filename=filename, data=data, grid=grid, header_row=header_row, signature=signature,
                name_col=name_col, phone_col=phone_col, section_col=section_col, rows=rows,
                diff=diff_contacts(conn, rows), columns=_columns(grid, header_row))


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


@router.get("/contacts/review/{pid}", response_class=HTMLResponse)
def contacts_review(request: Request, pid: int, name_col: str = "", phone_col: str = "", section_col: str = "",
                    conn=Depends(get_db)):
    sec = _int(section_col) if section_col != "" else None
    st = _review_state(conn, pid, _int(name_col), _int(phone_col), -1 if section_col == "none" else sec)
    if st is None:
        flash(request, "warn", "That upload has expired. Upload the file again.")
        return back("/contacts")
    names = {s["id"]: s["name"] for s in list_students(conn, include_inactive=True)}
    return render(request, "contacts_review.html", active="contacts", pid=pid, st=st, d=st["diff"], names=names,
                  pretty=pretty_phone)


@router.post("/contacts/review/{pid}/apply")
async def contacts_apply(request: Request, pid: int, conn=Depends(get_db)):
    form = await request.form()
    sec = str(form.get("section_col") or "")
    st = _review_state(conn, pid, _int(form.get("name_col")), _int(form.get("phone_col")),
                       -1 if sec in ("", "none") else _int(sec))
    if st is None:
        flash(request, "warn", "That upload has expired. Upload the file again.")
        return back("/contacts")
    d = st["diff"]
    apply_contact_diff(conn, d, st["filename"], file_hash(st["data"]))
    if st["signature"]:
        save_contact_columns(conn, st["signature"], [st["name_col"], st["phone_col"], st["section_col"]])
    delete_pending(conn, pid)
    flash(request, "ok", f"Contact list updated: {len(d.new)} new, {len(d.phone_changed)} numbers changed, "
                         f"{len(d.missing)} made inactive.")
    return back("/contacts")


@router.post("/contacts/shared/confirm")
async def shared_confirm(request: Request, conn=Depends(get_db)):
    form = await request.form()
    confirm_shared_number(conn, str(form.get("phone") or ""))
    flash(request, "ok", "Confirmed: these students share one parent's number.")
    return back("/contacts")


@router.post("/contacts/foreign/{sid}/confirm")
def foreign_confirm(request: Request, sid: int, conn=Depends(get_db)):
    try:
        confirm_foreign_number(conn, sid)
    except ValueError as e:
        flash(request, "error", str(e))
    else:
        flash(request, "ok", "Number confirmed.")
    return back("/contacts")


@router.post("/contacts/add")
async def contacts_add(request: Request, conn=Depends(get_db)):
    form = await request.form()
    try:
        add_student(conn, str(form.get("name") or ""), str(form.get("phone") or ""),
                    str(form.get("section") or "") or None)
    except ValueError as e:
        flash(request, "error", f"Couldn't add: {e}")
    else:
        flash(request, "ok", f"Added {form.get('name')}.")
    return back("/contacts")


def _student(conn, sid):
    return conn.execute("SELECT * FROM students WHERE id = ?", (sid,)).fetchone()


@router.get("/contacts/{sid}/edit", response_class=HTMLResponse)
def edit_page(request: Request, sid: int, conn=Depends(get_db)):
    s = _student(conn, sid)
    if s is None:
        return back("/contacts")
    return render(request, "student_edit.html", active="contacts", s=s, pretty=pretty_phone)


@router.post("/contacts/{sid}/edit", response_class=HTMLResponse)
async def edit_submit(request: Request, sid: int, conn=Depends(get_db)):
    s = _student(conn, sid)
    if s is None:
        return back("/contacts")
    form = await request.form()
    fields = {"name": str(form.get("name") or ""), "section": str(form.get("section") or ""),
              "notes": str(form.get("notes") or ""), "active": form.get("active") == "1"}
    phone = str(form.get("phone") or "").strip()
    if phone != (s["phone"] or s["phone_raw"] or ""):
        fields["phone"] = phone
    if form.get("unlink") == "1" and s["stud_id"]:
        fields["stud_id"] = None
        fields["name_in_marks"] = None
    try:
        update_student(conn, sid, **fields)
    except ValueError as e:
        return render(request, "student_edit.html", active="contacts", s=s, pretty=pretty_phone, error=str(e),
                      values={**fields, "phone": phone})
    flash(request, "ok", f"Saved {fields['name']}.")
    return back("/contacts")
