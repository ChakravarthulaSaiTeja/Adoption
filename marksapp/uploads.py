"""Uploaded files: read and check a marks file before it is added to a round, and keep files
waiting for the owner's confirmation in the database (a web server has no lasting disk)."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from functools import lru_cache

from marksapp.db import now_iso
from marksapp.examnames import ExamName, suggest_exam_name
from marksapp.readers.grid import Grid, NoTextInPdf, UnsupportedFile, file_hash, load_grid
from marksapp.readers.marks_layout import (OPTIONAL, REQUIRED, LayoutNotFound, ParsedMarksFile,
                                           header_signature, parse_marks_grid)
from marksapp.rounds import find_duplicate_exam, get_layout
from marksapp.settings import get_setting

NO_OCR = ("This PDF is a scanned image and OCR is not installed. Install Tesseract (see README) "
          "or ask for the Excel/PDF export.")
NO_TABLE = ("Couldn't find the marks table: no header row with a student ID and a name column. "
            "Map the columns by hand below.")
FIELD_LABELS = {"stud_id": "Student ID", "name": "Student name", "maths": "Maths", "physics": "Physics",
                "chemistry": "Chemistry", "section": "Section", "total": "Total"}


@dataclass
class UploadPreview:
    parsed: ParsedMarksFile | None
    name: ExamName | None
    duplicate: sqlite3.Row | None
    error: str | None
    via_ocr: bool
    grid: Grid | None = None


def _first_nonempty_row(grid: Grid) -> int:
    return next((i for i, r in enumerate(grid) if any(str(c).strip() for c in r)), 0)


@lru_cache(maxsize=8)
def _ocr_grid(data: bytes) -> tuple[tuple[str, ...], ...]:
    """OCR is slow: read each scanned file once, not again on every page load."""
    from marksapp.readers import ocr
    return tuple(tuple(r) for r in ocr.ocr_pdf_to_grid(data))


def _scanned_pdf_grid(data: bytes) -> tuple[Grid | None, str | None]:
    from marksapp.readers import ocr
    if not ocr.ocr_available():
        return None, NO_OCR
    return [list(r) for r in _ocr_grid(data)], None


def column_map_problems(cmap: dict[str, int | None]) -> list[str]:
    problems = [f"Choose a column for {FIELD_LABELS[f]}" for f in REQUIRED if cmap.get(f) is None]
    by_col: dict[int, list[str]] = {}
    for f in REQUIRED + OPTIONAL:
        if cmap.get(f) is not None:
            by_col.setdefault(cmap[f], []).append(FIELD_LABELS[f])
    problems += [" and ".join(labels) + " use the same column" for labels in by_col.values() if len(labels) > 1]
    return problems


def upload_warnings(parsed: ParsedMarksFile, via_ocr: bool) -> list[str]:
    warnings = []
    if via_ocr:
        warnings.append("Read from a scanned PDF. Every student from this file will need checking one by one.")
        if "total" not in parsed.column_map:
            warnings.append("The total column wasn't found in this scanned file, so totals can't be "
                            "cross-checked. Check every total by hand.")
    return warnings


def prepare_upload(conn: sqlite3.Connection, data: bytes, filename: str,
                   column_map: dict[str, int] | None, header_row: int | None = None) -> UploadPreview:
    via_ocr = False
    try:
        grid = load_grid(data, filename)
    except NoTextInPdf:
        grid, error = _scanned_pdf_grid(data)
        if grid is None:
            return UploadPreview(None, None, None, error, False)
        via_ocr = True
    except UnsupportedFile as e:
        return UploadPreview(None, None, None, str(e), False)
    if not grid:
        msg = "No text could be read from this scanned PDF." if via_ocr else "The file is empty."
        return UploadPreview(None, None, None, msg, via_ocr, grid)

    parsed = None
    if column_map is not None:
        hr = header_row if header_row is not None else _first_nonempty_row(grid)
        parsed = parse_marks_grid(grid, column_map, hr)
    else:
        try:
            parsed = parse_marks_grid(grid)
            if parsed.missing_fields:
                saved = get_layout(conn, parsed.header_signature)
                if saved:
                    parsed = parse_marks_grid(grid, saved, parsed.header_row)
        except LayoutNotFound:
            for i, row in enumerate(grid[:30]):
                saved = get_layout(conn, header_signature(row))
                if saved:
                    parsed = parse_marks_grid(grid, saved, i)
                    break
    if parsed is None:
        return UploadPreview(None, None, None, NO_TABLE, via_ocr, grid)
    name = suggest_exam_name(parsed.test_name, get_setting(conn, "exam_rules"))
    duplicate = find_duplicate_exam(conn, file_hash(data), parsed.test_name, parsed.test_date)
    return UploadPreview(parsed, name, duplicate, None, via_ocr, grid)


# --- files waiting for the owner's confirmation -------------------------------------------

def save_pending(conn: sqlite3.Connection, kind: str, filename: str, data: bytes) -> int:
    with conn:
        cur = conn.execute("INSERT INTO pending_uploads(kind, filename, data, created_at) VALUES (?, ?, ?, ?)",
                           (kind, filename, bytes(data), now_iso()))
    return cur.lastrowid


def get_pending(conn: sqlite3.Connection, pid: int) -> tuple[str, str, bytes] | None:
    row = conn.execute("SELECT kind, filename, data FROM pending_uploads WHERE id = ?", (pid,)).fetchone()
    return None if row is None else (row["kind"], row["filename"], bytes(row["data"]))


def delete_pending(conn: sqlite3.Connection, pid: int) -> None:
    with conn:
        conn.execute("DELETE FROM pending_uploads WHERE id = ?", (pid,))


def purge_pending(conn: sqlite3.Connection, older_than_hours: int = 24) -> None:
    from datetime import datetime, timedelta
    cutoff = (datetime.now() - timedelta(hours=older_than_hours)).isoformat(timespec="seconds")
    with conn:
        conn.execute("DELETE FROM pending_uploads WHERE created_at < ?", (cutoff,))
