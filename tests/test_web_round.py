import html
import re

from tests.fixtures import builders
from tests.web import csrf_of, post


def _start(c, conn):
    post(c, "/round/start", {"label": "Round of test"}, page_url="/round")
    return conn.execute("select max(id) from rounds").fetchone()[0]


def _upload(c, rid, name, data, ctype="application/octet-stream"):
    token = csrf_of(c.get(f"/round?round={rid}").text)
    return c.post(f"/round/{rid}/upload", data={"csrf": token}, files={"file": (name, data, ctype)})


def _add(c, review_url, extra=None):
    page = c.get(review_url).text
    data = {"exam_type": "Advance Exam", "exam_number": "4", "display": "Advance Exam - 4", **(extra or {})}
    add_form = re.search(r'<form method="post" action="[^"]*/add".*?</form>', page, re.S)
    assert add_form, "no Add form on the review page"
    for hidden in re.findall(r'<input type="hidden" name="(f_\w+|hr|manual)" value="([^"]*)"', add_form.group(0)):
        data.setdefault(hidden[0], hidden[1])
    return c.post(review_url.split("?")[0] + "/add", data={"csrf": csrf_of(page), **data})


def test_start_round_upload_review_add(logged_in, conn, marks_files):
    rid = _start(logged_in, conn)
    r = _upload(logged_in, rid, "adv4.xlsx", marks_files["xlsx"].read_bytes())
    assert r.status_code == 303 and f"/round/{rid}/review/" in r.headers["location"]
    review = logged_in.get(r.headers["location"]).text
    assert "8 students read" in review and "Advance Exam - 4" in review and "Maths 60" in review
    assert conn.execute("select count(*) from exams").fetchone()[0] == 0
    r = _add(logged_in, r.headers["location"])
    assert r.status_code == 303
    assert conn.execute("select display_name from exams").fetchone()[0] == "Advance Exam - 4"
    assert "Advance Exam - 4" in logged_in.get(f"/round?round={rid}").text


def test_upload_ignores_content_type(logged_in, conn, marks_files):
    rid = _start(logged_in, conn)
    r = _upload(logged_in, rid, "adv4.csv", marks_files["csv"].read_bytes(), ctype="")
    assert "8 students read" in logged_in.get(r.headers["location"]).text


def test_duplicate_needs_replace(logged_in, conn, marks_files):
    rid = _start(logged_in, conn)
    data = marks_files["xlsx"].read_bytes()
    _add(logged_in, _upload(logged_in, rid, "adv4.xlsx", data).headers["location"])
    url = _upload(logged_in, rid, "adv4-again.xlsx", data).headers["location"]
    assert "already imported" in logged_in.get(url).text
    _add(logged_in, url)  # no replace tick
    assert conn.execute("select count(*) from exams").fetchone()[0] == 1
    _add(logged_in, url, {"replace": "1"})
    assert conn.execute("select count(*) from exams").fetchone()[0] == 1
    assert conn.execute("select filename from exams").fetchone()[0] == "adv4-again.xlsx"


def test_scanned_pdf_is_explained(logged_in, conn, tmp_path):
    rid = _start(logged_in, conn)
    p = tmp_path / "scan.pdf"
    builders.write_blank_pdf(p)
    url = _upload(logged_in, rid, "scan.pdf", p.read_bytes()).headers["location"]
    assert "scanned" in logged_in.get(url).text


def test_manual_columns_and_problems(logged_in, conn):
    rid = _start(logged_in, conn)
    csv = b"Roll,Student,M,P,C,Grand\nA123,SYED AFREEN,12,8,5,25\n"
    url = _upload(logged_in, rid, "odd.csv", csv).headers["location"]
    page = html.unescape(logged_in.get(url).text)
    assert "Couldn't find the marks table" in page
    bad = logged_in.get(url + "?manual=1&hr=1&f_stud_id=0&f_name=1&f_maths=2&f_physics=2&f_chemistry=4").text
    assert "Maths and Physics use the same column" in bad
    good_url = url + "?manual=1&hr=1&f_stud_id=0&f_name=1&f_maths=2&f_physics=3&f_chemistry=4&f_total=5"
    assert "1 students read" in logged_in.get(good_url).text or "1 student read" in logged_in.get(good_url).text
    _add(logged_in, good_url)
    assert conn.execute("select count(*) from marks").fetchone()[0] == 1


def test_remove_exam(logged_in, conn, marks_files):
    rid = _start(logged_in, conn)
    _add(logged_in, _upload(logged_in, rid, "adv4.xlsx", marks_files["xlsx"].read_bytes()).headers["location"])
    eid = conn.execute("select id from exams").fetchone()[0]
    post(logged_in, f"/round/exam/{eid}/remove", page_url=f"/round?round={rid}")
    assert conn.execute("select count(*) from exams").fetchone()[0] == 0
