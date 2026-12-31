from tests.fixtures import builders
from tests.helpers import seed_contacts, seed_round
from tests.web import post


def _upload_contacts(c, tmp_path):
    path = tmp_path / "contacts.xlsx"
    builders.write_contacts_xlsx(path)
    from tests.web import csrf_of
    token = csrf_of(c.get("/contacts").text)
    return c.post("/contacts/upload", data={"csrf": token},
                  files={"file": ("contacts.xlsx", path.read_bytes(), "application/octet-stream")})


def test_upload_review_apply(logged_in, conn, tmp_path):
    r = _upload_contacts(logged_in, tmp_path)
    assert r.status_code == 303 and "/contacts/review/" in r.headers["location"]
    review = logged_in.get(r.headers["location"])
    assert review.status_code == 200
    assert "8 rows read" in review.text and "New students" in review.text and "98765432" in review.text
    assert conn.execute("select count(*) from students").fetchone()[0] == 0  # nothing until Apply
    r = post(logged_in, r.headers["location"] + "/apply", {"name_col": "0", "phone_col": "1", "section_col": ""},
             page_url=r.headers["location"])
    assert r.status_code == 303 and r.headers["location"] == "/contacts"
    assert conn.execute("select count(*) from students").fetchone()[0] == 8
    page = logged_in.get("/contacts").text
    assert "Meghana Sri Pallapu" in page and "Yes, same parent" in page


def test_shared_and_foreign_confirm(logged_in, conn, tmp_path):
    from marksapp.contacts import unconfirmed_foreign_numbers, unconfirmed_shared_numbers, update_student
    ids = seed_contacts(conn, tmp_path)
    post(logged_in, "/contacts/shared/confirm", {"phone": "+919876543205"}, page_url="/contacts")
    assert unconfirmed_shared_numbers(conn) == []
    update_student(conn, ids["Syed Afreen"], phone="+971501234567")
    assert "+971501234567" in logged_in.get("/contacts").text
    post(logged_in, f"/contacts/foreign/{ids['Syed Afreen']}/confirm", page_url="/contacts")
    assert unconfirmed_foreign_numbers(conn) == []


def test_edit_phone_error_keeps_old_number(logged_in, conn, tmp_path):
    ids = seed_contacts(conn, tmp_path)
    sid = ids["Syed Afreen"]
    r = post(logged_in, f"/contacts/{sid}/edit", {"name": "Syed Afreen", "phone": "123", "section": "",
                                                  "notes": "", "active": "1"}, page_url=f"/contacts/{sid}/edit")
    assert r.status_code == 200 and "Must be 10 digits" in r.text
    assert conn.execute("select phone from students where id=?", (sid,)).fetchone()[0] == "+919876543208"
    r = post(logged_in, f"/contacts/{sid}/edit", {"name": "Syed Afreen", "phone": "9000000001", "section": "PR4",
                                                  "notes": "", "active": "1"}, page_url=f"/contacts/{sid}/edit")
    assert r.status_code == 303
    assert conn.execute("select phone, section from students where id=?", (sid,)).fetchone()[0] == "+919000000001"


def test_search_and_add(logged_in, conn, tmp_path):
    seed_contacts(conn, tmp_path)
    page = logged_in.get("/contacts?q=nakka").text
    assert "Nakka Ravi Teja" in page and "Syed Afreen" not in page
    post(logged_in, "/contacts/add", {"name": "New Child", "phone": "9876500000", "section": ""}, page_url="/contacts")
    assert conn.execute("select count(*) from students where name='New Child'").fetchone()[0] == 1


def test_unsupported_upload_is_explained(logged_in, tmp_path):
    from tests.web import csrf_of
    token = csrf_of(logged_in.get("/contacts").text)
    r = logged_in.post("/contacts/upload", data={"csrf": token}, files={"file": ("notes.docx", b"x", "")})
    assert r.status_code == 303
    assert "Unsupported file type" in logged_in.get("/contacts").text


def test_home_shows_steps_after_round(logged_in, conn, tmp_path):
    seed_contacts(conn, tmp_path)
    seed_round(conn, tmp_path)
    page = logged_in.get("/").text
    assert "students to confirm" in page and "Advance Exam - 4" in page
