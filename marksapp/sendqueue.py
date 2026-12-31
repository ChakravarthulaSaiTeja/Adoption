"""Which approved message to send next, and how far a round's sending has got."""
from __future__ import annotations

import sqlite3

from marksapp.outbox import OutboxRec, drop_stale_approvals, get_outbox
from marksapp.results import StudentResult, build_results
from marksapp.sending.api import round_shape
from marksapp.settings import get_setting

QUEUE_STATES = ("approved", "failed")


def next_to_send(conn: sqlite3.Connection, round_id: int,
                 only: set[int] | None) -> tuple[OutboxRec, StudentResult] | None:
    drop_stale_approvals(conn, round_id)
    results = {s.student_id: s for s in build_results(conn, round_id).students}
    queue = [r for r in get_outbox(conn, round_id).values()
             if r.status in QUEUE_STATES and r.student_id in results
             and (only is None or r.student_id in only)]
    queue.sort(key=lambda r: results[r.student_id].name.lower())
    return (queue[0], results[queue[0].student_id]) if queue else None


def send_totals(out: dict) -> tuple[int, int]:
    """(sent, total) for the progress bar. Unknown and in-flight messages count as not sent yet."""
    sent = sum(1 for r in out.values() if r.status in ("sent", "accepted"))
    open_ = sum(1 for r in out.values() if r.status in ("approved", "failed", "unknown", "sending"))
    return sent, sent + open_


def missing_template(conn: sqlite3.Connection, results: dict, out: dict) -> str | None:
    """The exam combination of this round, if no API template is set for it."""
    waiting = [r for r in out.values() if r.status in QUEUE_STATES and r.student_id in results]
    if not waiting:
        return None
    shape = round_shape(results[waiting[0].student_id])
    return None if (get_setting(conn, "api").get("templates") or {}).get(shape) else shape
