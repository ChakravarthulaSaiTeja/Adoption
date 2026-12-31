import pytest
import json

from marksapp import audit
from marksapp.db import data_dir, init_db


def test_tables_created_and_idempotent(conn):
    init_db(conn)
    init_db(conn)
    names = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    assert {"settings", "students", "contact_imports", "ignored_ids", "layouts", "rounds", "exams",
            "marks", "unreadable_rows", "messages", "audit_log"} <= names


def test_foreign_keys_on(conn):
    assert conn.execute("pragma foreign_keys").fetchone()[0] == 1


def test_data_dir_env(tmp_path, monkeypatch):
    monkeypatch.setenv("MARKSAPP_DATA_DIR", str(tmp_path / "x"))
    assert data_dir() == tmp_path / "x" and (tmp_path / "x").is_dir()


@pytest.mark.sqlite_only
def test_db_file_lives_in_data_dir(conn, tmp_path):
    assert (tmp_path / "data" / "marks.db").exists()


def test_audit_log(conn):
    audit.log(conn, "first", a=1)
    audit.log(conn, "second", b="x")
    rows = audit.recent(conn)
    assert [r["action"] for r in rows] == ["second", "first"]
    assert json.loads(rows[0]["details"]) == {"b": "x"}


def test_data_dir_default_is_next_to_the_app(tmp_path, monkeypatch):
    from pathlib import Path
    monkeypatch.delenv("MARKSAPP_DATA_DIR", raising=False)
    monkeypatch.chdir(tmp_path)  # started from some other folder
    assert data_dir() == Path(__file__).resolve().parent.parent / "data"


def test_row_behaves_like_sqlite_row():
    from marksapp.db import Row
    r = Row(("id", "name"), (1, "A"))
    assert r["name"] == "A" and r[0] == 1 and list(r.keys()) == ["id", "name"]
    assert tuple(r) == (1, "A") and dict(r) == {"id": 1, "name": "A"} and len(r) == 2


def test_libsql_adapter_round_trip(tmp_path):
    import libsql

    from marksapp.db import LibsqlConnection
    c = LibsqlConnection(libsql.connect(str(tmp_path / "x.db")))
    init_db(c)
    with c:
        cur = c.execute("insert into rounds(label, created_at) values (?, ?)", ("r", "t"))
    assert cur.lastrowid == 1
    row = c.execute("select id, label from rounds").fetchone()
    assert row["label"] == "r" and row[0] == 1
    assert [r["label"] for r in c.execute("select label from rounds")] == ["r"]
    try:
        with c:
            c.execute("insert into rounds(label, created_at) values (?, ?)", ("s", "t"))
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert c.execute("select count(*) from rounds").fetchone()[0] == 1  # rolled back


def test_connect_uses_turso_when_configured(tmp_path, monkeypatch):
    import marksapp.db as db
    seen = {}

    def fake_connect(url, auth_token=""):
        seen.update(url=url, token=auth_token)
        import libsql
        return libsql.connect(str(tmp_path / "remote.db"))
    monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://example.turso.io")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "tok")
    monkeypatch.setattr(db, "_libsql_connect", fake_connect)
    c = db.connect()
    assert seen == {"url": "libsql://example.turso.io", "token": "tok"} and db.using_turso()
    assert isinstance(c, db.LibsqlConnection)


def test_each_request_gets_its_own_connection(conn):
    from marksapp.db import connect
    a, b = connect(), connect()
    assert a is not b
    a.execute("insert into rounds(label, created_at) values ('x', 't')")
    a.rollback()  # a failed request's transaction is abandoned…
    assert b.execute("select count(*) from rounds").fetchone()[0] == 0  # …and the other one is unaffected
    a.close(); b.close()


def test_lastrowid_belongs_to_its_own_statement(tmp_path):
    import libsql

    from marksapp.db import LibsqlConnection
    c = LibsqlConnection(libsql.connect(str(tmp_path / "y.db")))
    init_db(c)
    with c:
        cur = c.execute("insert into rounds(label, created_at) values ('r', 't')")
        for _ in range(3):
            c.execute("insert into audit_log(ts, action, details) values ('t', 'a', '{}')")
    assert cur.lastrowid == 1  # not the audit row inserted afterwards


def test_row_keys_ignore_case_like_sqlite():
    from marksapp.db import Row
    r = Row(("id", "ACTION"), (1, "login"))
    assert r["action"] == "login" and r["ACTION"] == "login" and list(r.keys()) == ["id", "action"]
