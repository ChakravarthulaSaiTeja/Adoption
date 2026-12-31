from marksapp.contacts import update_student
from marksapp.messages import message_settings
from marksapp.outbox import approve, drop_stale_approvals as drop_stale, get_outbox, mark_sent
from marksapp.sendqueue import next_to_send
from tests.helpers import linked_round


def test_next_to_send_skips_changed(conn, tmp_path):
    rid, rr = linked_round(conn, tmp_path)
    ids = approve(conn, rid, rr.students, message_settings(conn))
    update_student(conn, ids[0], phone="9000000001")  # this approval is now stale
    assert drop_stale(conn, rid) == 1
    rec, res = next_to_send(conn, rid, None)
    assert rec.student_id != ids[0] and ids[0] not in get_outbox(conn, rid)
    assert res.student_id == rec.student_id


def test_next_to_send_respects_only(conn, tmp_path):
    rid, rr = linked_round(conn, tmp_path)
    ids = approve(conn, rid, rr.students, message_settings(conn))
    rec, _ = next_to_send(conn, rid, {ids[-1]})
    assert rec.student_id == ids[-1]


def test_next_to_send_none_when_all_sent(conn, tmp_path):
    rid, rr = linked_round(conn, tmp_path)
    approve(conn, rid, rr.students, message_settings(conn))
    for rec in get_outbox(conn, rid).values():
        mark_sent(conn, rec.id)
    assert next_to_send(conn, rid, None) is None
