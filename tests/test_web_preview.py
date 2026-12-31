import html

from marksapp.messages import message_settings
from marksapp.outbox import approve, get_outbox
from marksapp.results import build_results
from marksapp.settings import get_setting, set_setting
from tests.helpers import linked_round
from tests.web import post


def test_list_and_approve_all_ready(logged_in, conn, tmp_path):
    rid, rr = linked_round(conn, tmp_path)
    page = html.unescape(logged_in.get(f"/preview?round={rid}").text)
    assert "🟢 Ready" in page and "🔴 Blocked" in page
    ready = {s.student_id for s in rr.students if s.status == "ready"}
    assert f"Approve all Ready ({len(ready)})" in page
    post(logged_in, "/preview/approve-ready", {"round": str(rid)}, page_url=f"/preview?round={rid}")
    assert set(get_outbox(conn, rid)) == ready


def test_blocked_student_cannot_be_approved(logged_in, conn, tmp_path):
    rid, rr = linked_round(conn, tmp_path)
    blocked = next(s for s in rr.students if s.blocking)
    url = f"/preview/{rid}/student/{blocked.student_id}"
    page = html.unescape(logged_in.get(url).text)
    assert 'class="wa-bubble"' in page and "To:" in page
    post(logged_in, url + "/approve", page_url=url)
    assert blocked.student_id not in get_outbox(conn, rid)


def test_review_student_approved_after_checking(logged_in, conn, tmp_path):
    from marksapp.contacts import update_student
    ids = linked_round(conn, tmp_path)[0], None
    rid = ids[0]
    afreen = next(s for s in build_results(conn, rid).students if s.name == "Syed Afreen")
    update_student(conn, afreen.student_id, stud_id="999")  # absent from both files: needs a look, not blocked
    s = next(x for x in build_results(conn, rid).students if x.student_id == afreen.student_id)
    assert s.status == "review" and not s.blocking
    url = f"/preview/{rid}/student/{s.student_id}"
    assert "Approve after checking" in logged_in.get(url).text
    post(logged_in, url + "/approve", page_url=url)
    assert get_outbox(conn, rid)[s.student_id].status == "approved"


def test_format_change_clears_approvals_with_notice(logged_in, conn, tmp_path):
    rid, rr = linked_round(conn, tmp_path)
    approve(conn, rid, rr.students, message_settings(conn))
    m = get_setting(conn, "message")
    m["include_name"] = True
    set_setting(conn, "message", m)
    page = logged_in.get(f"/preview?round={rid}").text
    assert "approvals were cleared" in page and get_outbox(conn, rid) == {}


def test_skip_student(logged_in, conn, tmp_path):
    rid, rr = linked_round(conn, tmp_path)
    s = next(x for x in rr.students if x.status == "ready")
    url = f"/preview/{rid}/student/{s.student_id}"
    post(logged_in, url + "/skip", page_url=url)
    assert get_outbox(conn, rid)[s.student_id].status == "skipped"
