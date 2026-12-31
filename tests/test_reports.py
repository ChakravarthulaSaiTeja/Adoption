import io

import openpyxl

from marksapp.messages import message_settings
from marksapp.outbox import approve, get_outbox, mark_failed, mark_sent, skip
from marksapp.reports import REPORT_COLUMNS, message_log, report_xlsx, round_counts, round_report, student_history
from tests.helpers import linked_round


def test_counts_and_report(conn, tmp_path):
    rid, rr = linked_round(conn, tmp_path)
    ids = approve(conn, rid, rr.students, message_settings(conn))
    out = get_outbox(conn, rid)
    mark_sent(conn, out[ids[0]].id)
    mark_failed(conn, out[ids[1]].id, "Number not on WhatsApp")
    skip(conn, rid, [ids[2]])
    c = round_counts(conn, rid)
    assert c["Sent"] == 1 and c["Failed"] == 1 and c["Skipped"] == 1
    assert c["Pending"] == len(rr.students) - 3
    rows = round_report(conn, rid)
    assert list(rows[0]) == REPORT_COLUMNS == ["Student", "WhatsApp", "Status", "Method", "Sent at", "Attempts",
                                               "Error"]
    assert len(rows) == len(rr.students)
    assert "Number not on WhatsApp" in {r["Error"] for r in rows}
    wb = openpyxl.load_workbook(io.BytesIO(report_xlsx(rows, REPORT_COLUMNS)))
    assert wb.active.max_row == len(rows) + 1
    assert [c.value for c in wb.active[1]] == REPORT_COLUMNS


def test_history(conn, tmp_path):
    rid, rr = linked_round(conn, tmp_path)
    s = next(x for x in rr.students if x.name == "Muddana Venkata Sai Srinivas Rao")
    h = student_history(conn, s.student_id)
    assert list(h[0]) == ["Round", "Exam", "Test date", "Maths", "Physics", "Chemistry", "Total"]
    assert [r["Exam"] for r in h] == ["Advance Exam - 4", "Mains Exam - 4"]
    assert h[0]["Chemistry"] == "-7" and h[0]["Total"] == "32"


def test_message_log(conn, tmp_path):
    rid, rr = linked_round(conn, tmp_path)
    [sid] = approve(conn, rid, [s for s in rr.students if s.status == "ready"][:1], message_settings(conn))
    mark_sent(conn, get_outbox(conn, rid)[sid].id)
    log = message_log(conn, sid)
    assert list(log[0]) == ["Round", "Status", "WhatsApp", "Method", "Sent at", "Message"]
    assert log[0]["Status"] == "Sent"


def test_sent_record_survives_resend_and_change(conn, tmp_path):
    from marksapp.contacts import update_student
    from marksapp.outbox import check_current, reset_for_resend
    from marksapp.results import build_results
    rid, rr = linked_round(conn, tmp_path)
    s = next(x for x in rr.students if x.status == "ready")
    ms = message_settings(conn)
    approve(conn, rid, [s], ms)
    rec = get_outbox(conn, rid)[s.student_id]
    mark_sent(conn, rec.id)
    reset_for_resend(conn, rec.id)
    update_student(conn, s.student_id, phone="9000000001")
    fresh = next(x for x in build_results(conn, rid).students if x.student_id == s.student_id)
    assert check_current(conn, get_outbox(conn, rid)[s.student_id], fresh, ms) is False
    log = message_log(conn, s.student_id)
    sent = [r for r in log if r["Status"] == "Sent"]
    assert len(sent) == 1 and sent[0]["WhatsApp"] == "+91 " + s.phone[3:8] + " " + s.phone[8:]
    assert sent[0]["Message"] == rec.body


def test_report_keeps_sent_student_after_unlink(conn, tmp_path):
    from marksapp.contacts import update_student
    rid, rr = linked_round(conn, tmp_path)
    s = next(x for x in rr.students if x.status == "ready")
    approve(conn, rid, [s], message_settings(conn))
    mark_sent(conn, get_outbox(conn, rid)[s.student_id].id)
    update_student(conn, s.student_id, stud_id=None)
    rows = [r for r in round_report(conn, rid) if r["Student"] == s.name]
    assert len(rows) == 1 and rows[0]["Status"] == "Sent"
