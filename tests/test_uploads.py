from marksapp.uploads import column_map_problems, prepare_upload, upload_warnings
from tests.fixtures import builders
from tests.helpers import seed_round


def test_prepare_upload_reads_sample(conn, marks_files):
    p = marks_files["pdf"]
    up = prepare_upload(conn, p.read_bytes(), p.name, None)
    assert up.error is None and up.name.display == "Advance Exam - 4" and len(up.parsed.rows) == 8
    assert up.duplicate is None and up.via_ocr is False


def test_prepare_upload_flags_duplicate(conn, tmp_path, marks_files):
    seed_round(conn, tmp_path, mains=False)
    p = marks_files["xlsx"]
    assert prepare_upload(conn, p.read_bytes(), p.name, None).duplicate is not None


def test_prepare_upload_scanned_pdf(conn, tmp_path):
    p = tmp_path / "s.pdf"
    builders.write_blank_pdf(p)
    assert "scanned" in prepare_upload(conn, p.read_bytes(), p.name, None).error


def test_prepare_upload_uses_saved_layout(conn):
    from marksapp.readers.marks_layout import parse_marks_grid
    from marksapp.rounds import save_layout
    g = [["Roll", "Student", "M", "P", "C", "Grand"], ["A123", "SYED AFREEN", "12", "8", "5", "25"]]
    data = "\n".join(",".join(r) for r in g).encode()
    first = prepare_upload(conn, data, "odd.csv", None)
    assert first.parsed is None and "student ID" in first.error and first.grid
    cmap = {"stud_id": 0, "name": 1, "maths": 2, "physics": 3, "chemistry": 4, "total": 5}
    manual = prepare_upload(conn, data, "odd.csv", cmap)
    assert len(manual.parsed.rows) == 1
    save_layout(conn, manual.parsed.header_signature, cmap)
    again = prepare_upload(conn, data, "odd.csv", None)
    assert again.error is None and len(again.parsed.rows) == 1


def test_column_map_problems():
    assert column_map_problems({"stud_id": 0, "name": 1, "maths": 2, "physics": 2, "chemistry": 4}) == \
        ["Maths and Physics use the same column"]
    assert "Choose a column for Chemistry" in column_map_problems({"stud_id": 0, "name": 1, "maths": 2,
                                                                  "physics": 3})
    assert column_map_problems({"stud_id": 0, "name": 1, "maths": 2, "physics": 3, "chemistry": 4,
                                "section": None, "total": 5}) == []


def test_ocr_file_without_total_column_warns(conn):
    from marksapp.readers.marks_layout import parse_marks_grid
    g = [["ROLL NO", "NAME", "MAT", "PHY", "CHE"], ["1", "SYED AFREEN", "12", "8", "5"]]
    parsed = parse_marks_grid(g)
    assert any("total column wasn't found" in w for w in upload_warnings(parsed, via_ocr=True))
    assert not any("total column" in w for w in upload_warnings(parsed, via_ocr=False))


def test_pending_uploads_round_trip(conn):
    from marksapp.uploads import delete_pending, get_pending, purge_pending, save_pending
    pid = save_pending(conn, "marks", "adv4.xlsx", b"\x00\x01binary\xff")
    assert get_pending(conn, pid) == ("marks", "adv4.xlsx", b"\x00\x01binary\xff")
    delete_pending(conn, pid)
    assert get_pending(conn, pid) is None
    old = save_pending(conn, "contacts", "c.csv", b"a,b")
    with conn:
        conn.execute("UPDATE pending_uploads SET created_at = '2000-01-01T00:00:00' WHERE id = ?", (old,))
    keep = save_pending(conn, "contacts", "d.csv", b"c,d")
    purge_pending(conn, older_than_hours=24)
    assert get_pending(conn, old) is None and get_pending(conn, keep) is not None
