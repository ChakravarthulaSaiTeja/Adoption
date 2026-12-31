from fastapi import APIRouter, Depends

from marksapp.web.security import require_owner

router = APIRouter(dependencies=[Depends(require_owner)])


from fastapi import Request  # noqa: E402

from marksapp.contacts import add_student  # noqa: E402
from marksapp.web.deps import get_db  # noqa: E402
from marksapp.web.render import back, flash  # noqa: E402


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
