import html
import re

from marksapp.contacts import add_student, update_student
from marksapp.results import build_results
from marksapp.rounds import list_exams
from tests.fixtures import builders
from tests.helpers import add_file, confirm_proposed, seed_contacts, seed_round
from tests.web import csrf_of, post


def _links_form(c, rid):
    page = c.get(f"/attention?round={rid}").text
    form = re.search(r'<form method="post" action="/attention/links".*?</form>', page, re.S).group(0)
    fields = dict(re.findall(r'<input type="checkbox" name="(link_[^"]+)" value="([^"]+)" checked', form))
    for name, block in re.findall(r'<select name="(link_[^"]+)">(.*?)</select>', form, re.S):
        fields[name] = re.search(r'<option value="([^"]+)" selected', block).group(1)
    return page, fields


def test_save_links_with_defaults_links_exact_matches(logged_in, conn, tmp_path):
    seed_contacts(conn, tmp_path)
    rid = seed_round(conn, tmp_path)
    page, fields = _links_form(logged_in, rid)
    assert "Confirm students" in page and len(fields) == 8
    logged_in.post("/attention/links", data={"csrf": csrf_of(page), "round": str(rid), **fields})
    assert conn.execute("select count(*) from students where stud_id is not null").fetchone()[0] == 6


def test_pick_candidate_and_not_mine(logged_in, conn, tmp_path):
    ids = seed_contacts(conn, tmp_path)
    rid = seed_round(conn, tmp_path)
    page, fields = _links_form(logged_in, rid)
    fields["link_100000002"] = str(ids["Gorantla Sai Kartik"])  # the owner picks the candidate
    fields["link_100000004"] = "not_mine"
    logged_in.post("/attention/links", data={"csrf": csrf_of(page), "round": str(rid), **fields})
    assert conn.execute("select stud_id from students where id=?", (ids["Gorantla Sai Kartik"],)).fetchone()[0] \
        == "100000002"
    assert conn.execute("select count(*) from ignored_ids where stud_id='100000004'").fetchone()[0] == 1


def test_link_not_found_needs_confirmation(logged_in, conn, tmp_path):
    extra = add_student(conn, "Extra Student", "9876543300")
    rid = seed_round(conn, tmp_path, mains=False)
    page = logged_in.get(f"/attention?round={rid}").text
    assert "Not found on your list" in page
    post(logged_in, "/attention/link", {"round": str(rid), "stud_id": "100000001", "student_id": str(extra)},
         page_url=f"/attention?round={rid}")
    assert conn.execute("select stud_id from students where id=?", (extra,)).fetchone()[0] is None
    post(logged_in, "/attention/link", {"round": str(rid), "stud_id": "100000001", "student_id": str(extra),
                                        "confirm": "yes"}, page_url=f"/attention?round={rid}")
    assert conn.execute("select stud_id from students where id=?", (extra,)).fetchone()[0] == "100000001"


def test_total_choice_and_mark_edit(logged_in, conn, tmp_path):
    from marksapp.results import edit_mark
    seed_contacts(conn, tmp_path)
    rid = seed_round(conn, tmp_path, mains=False)
    confirm_proposed(conn, rid)
    afreen = next(s for s in build_results(conn, rid).students if s.name == "Syed Afreen")
    row_id = afreen.exams[0].mark_row_id
    edit_mark(conn, row_id, "total_in_file", "26")
    assert "does not match" in html.unescape(logged_in.get(f"/attention?round={rid}").text)
    post(logged_in, "/attention/total", {"round": str(rid), "mark_row_id": str(row_id), "choice": "sum"},
         page_url=f"/attention?round={rid}")
    afreen = next(s for s in build_results(conn, rid).students if s.name == "Syed Afreen")
    assert afreen.status == "ready"
    post(logged_in, "/attention/marks", {"round": str(rid), "mark_row_id": str(row_id), "maths": "13",
                                         "physics": "8", "chemistry": "5"}, page_url=f"/attention?round={rid}")
    afreen = next(s for s in build_results(conn, rid).students if s.name == "Syed Afreen")
    assert afreen.exams[0].maths.display() == "13"


def test_absent_and_duplicate_rows_are_explained(logged_in, conn, tmp_path):
    ids = seed_contacts(conn, tmp_path)
    rid = seed_round(conn, tmp_path)
    confirm_proposed(conn, rid)
    update_student(conn, ids["Syed Afreen"], stud_id="999")
    g = builders.marks_grid(test_name="JEE(Adv)/WTA-9")
    g.append(list(g[-1]))
    p = tmp_path / "dup.xlsx"
    builders.write_xlsx(g, p)
    add_file(conn, rid, p)
    text = html.unescape(logged_in.get(f"/attention?round={rid}").text)
    assert "Absent from Advance Exam - 4" in text and "Replace the earlier import" in text


def test_accept_flagged_name(logged_in, conn, tmp_path):
    ids = seed_contacts(conn, tmp_path)
    rid = seed_round(conn, tmp_path, mains=False)
    confirm_proposed(conn, rid)
    update_student(conn, ids["Syed Afreen"], name="Afreen")  # saved name now very different
    with conn:
        conn.execute("update students set name_in_marks = NULL where id = ?", (ids["Syed Afreen"],))
    page = html.unescape(logged_in.get(f"/attention?round={rid}").text)
    assert "SYED AFREEN" in page and "Yes, SYED AFREEN is Afreen" in page
    post(logged_in, "/attention/accept-name", {"round": str(rid), "student_id": str(ids["Syed Afreen"]),
                                               "name": "SYED AFREEN"}, page_url=f"/attention?round={rid}")
    assert ids["Syed Afreen"] not in build_results(conn, rid).name_flags
