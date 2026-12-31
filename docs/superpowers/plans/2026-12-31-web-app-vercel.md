# Online, iPhone-Ready Web App on Vercel — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Streamlit screens with a phone-first FastAPI web app that
Vercel can run, with the data in Turso. The existing engine and its safety checks
stay unchanged.

**Architecture:**
- **Engine modules (`marksapp/*.py`) stay.** They gain:
  - a DB adapter (sqlite3 locally, libsql/Turso online)
  - pandas-free readers and reports
  - moved helper modules
- **The new `marksapp/web/` package** holds FastAPI routes and Jinja2 templates.
  Static CSS/JS lives in `public/static/`, which Vercel serves from its CDN and the
  app also serves locally.
- **`app.py` exports `app`.**

**Tech Stack:**
- Python 3.12, FastAPI, Jinja2, python-multipart, itsdangerous (sessions)
- libsql, openpyxl, xlrd, pdfplumber, rapidfuzz, requests, cryptography
- Tests: pytest, httpx (TestClient), reportlab; `turso dev` for the libSQL test run
- Playwright for the live check

**Spec:** `docs/superpowers/specs/2026-12-31-web-app-vercel-design.md`

## Global Constraints

**Safety**
- No change to the engine's safety behaviour. Every engine test from before keeps
  its assertions; only tests of the removed Streamlit pages go, and their checks
  move to web tests.
- Every POST route checks the CSRF token and the login. Only `/login`, `/setup`
  and `/static/*` are open without a session.

**Hosted mode and deployment**
- **Hosted mode** = environment variable `VERCEL` is set. In hosted mode:
  - without `TURSO_DATABASE_URL` → every page shows the setup page
  - without `SECRET_KEY` → the same
- **Session cookie:** HTTP-only, `SameSite=Lax`, `Secure` in hosted mode, 12-hour
  max age.
- **Login lock:** 5 failures within 15 minutes lock login for 15 minutes.
- **The WhatsApp link default is `"app"`** (`whatsapp://send?phone=&text=`).
  `"desktop"` stays as an alias of `"app"` for stored settings.
- No pandas, streamlit, PyMuPDF or pytesseract in `requirements.txt`. OCR lives in
  an optional `requirements-ocr.txt`.
- No real student data in the repo.

**Layout**
- The layout must not scroll sideways at 390 px width (iPhone).

## Review Focus

1. **A file uploaded on the phone:** a Safari upload of `.xlsx` can arrive with an
   odd or empty content type. The reader must go by file name and bytes, not the
   type → Task 5 `test_upload_ignores_content_type`.
2. **A session that expires mid-round:** a POST without a valid session or token
   redirects to login and changes nothing → Task 3 `test_post_without_session_changes_nothing`.
3. **A Turso connection dropped between requests:** each request opens its own
   connection, so a failed one never leaves a half-done transaction → Task 1
   `test_each_request_gets_its_own_connection`.
4. **Double-tapping "✅ Sent — next" on the phone:** the second tap must not mark a
   second student → Task 8 `test_double_tap_sent_marks_only_that_message`.
5. **A long round sent by API inside Vercel's time limit:** sending goes in batches
   of at most 8 messages per request, and continues → Task 8
   `test_api_send_is_batched`.

---

## File Structure

```
app.py                              from marksapp.web.main import create_app; app = create_app()
marksapp/db.py                      connect(): sqlite3 or libsql adapter; LibsqlConnection, Row
marksapp/uploads.py          NEW    prepare_upload, UploadPreview, column_map_problems, upload_warnings, pending uploads
marksapp/sendqueue.py        NEW    next_to_send, send_totals, missing_template
marksapp/steps.py            NEW    Step, round_steps
marksapp/secrets_store.py           encrypted in DB (settings key "secrets"), env override
marksapp/sending/method.py          sending_method(conn), remove_api_key(conn), round_shapes(conn)
marksapp/reports.py                 lists of dicts + openpyxl export (no pandas)
marksapp/readers/grid.py            openpyxl/xlrd instead of pandas
marksapp/web/__init__.py
marksapp/web/main.py         NEW    create_app(), middleware, error handling, static mount
marksapp/web/security.py     NEW    hosted(), secret_key(), csrf, login lock, require_login
marksapp/web/render.py       NEW    templates env, render(), flash
marksapp/web/format.py       NEW    bubble, status_label, chip, whatsapp_link (from ui/style.py)
marksapp/web/routes/*.py     NEW    auth, home, contacts, rounds, attention, preview, send, reports, settings
marksapp/web/templates/*.html NEW
public/static/app.css, app.js NEW
marksapp/ui/  REMOVED; .streamlit/ REMOVED
.python-version (3.12), .vercelignore, requirements*.txt, README.md
tests/ web tests: test_web_*.py; moved helper tests
```

---

### Task 1: Database adapter for Turso

**Files:** Modify `marksapp/db.py`, `tests/conftest.py`. Test: `tests/test_db.py`.

**Interfaces:**
- **Produces in `marksapp/db.py`:**
  - `Row`: supports `row["c"]`, `row[0]`, `keys()`, `tuple(row)`, `dict(row)` and
    `==` with a tuple.
  - `LibsqlConnection(raw)` with:
    - `execute`, `executemany`, `executescript`
    - `commit`, `rollback`, `close`
    - `in_transaction`
    - `__enter__` / `__exit__` (commit, or roll back on error)
  - Cursors returned by `execute` give `fetchone`, `fetchall`, iteration,
    `rowcount` and `lastrowid`, with rows as `Row`.
  - `connect(path=None, check_same_thread=True)`:
    - if `TURSO_DATABASE_URL` (or `LIBSQL_URL`) is set → `libsql.connect(url, auth_token=TURSO_AUTH_TOKEN or "")`, wrapped
    - otherwise → sqlite3 as now
    - both run `init_db`
  - `using_turso() -> bool`
- **Test switch:** `MARKSAPP_TEST_LIBSQL_URL`. When set, the `conn` fixture points
  `TURSO_DATABASE_URL` at it and empties every table first, so the whole suite runs
  against a real libSQL server.

- [ ] **Step 1: Failing tests**

```python
def test_row_behaves_like_sqlite_row():
    r = Row(("id", "name"), (1, "A"))
    assert r["name"] == "A" and r[0] == 1 and list(r.keys()) == ["id", "name"]
    assert tuple(r) == (1, "A") and dict(r) == {"id": 1, "name": "A"}

def test_libsql_adapter_round_trip(tmp_path, monkeypatch):     # local libsql file stands in for Turso
    import libsql
    c = LibsqlConnection(libsql.connect(str(tmp_path / "x.db"))); init_db(c)
    with c:
        cur = c.execute("insert into rounds(label, created_at) values (?, ?)", ("r", "t"))
    assert cur.lastrowid == 1 and c.execute("select label from rounds").fetchone()["label"] == "r"

def test_each_request_gets_its_own_connection(monkeypatch, tmp_path): ...
```

`test_each_request_gets_its_own_connection`: two `connect()` calls return different
objects, and a failed transaction on one leaves the other usable.

- [ ] **Step 2: Run** — expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the full suite on SQLite, then again against `turso dev`**
  (`MARKSAPP_TEST_LIBSQL_URL=http://127.0.0.1:8089`). Expected: both pass. Any engine
  SQL that libSQL rejects is fixed in the engine with a ruling.
- [ ] **Step 5: Commit** `feat: Turso/libSQL database adapter`

---

### Task 2: pandas-free readers and reports; helpers moved out of Streamlit

**Files:**
- Modify: `marksapp/readers/grid.py`, `marksapp/reports.py`, `marksapp/secrets_store.py`, `marksapp/sending/method.py`
- Create: `marksapp/uploads.py`, `marksapp/sendqueue.py`, `marksapp/steps.py`, `marksapp/web/format.py`
- Remove: `marksapp/ui/`, `.streamlit/`, the Streamlit-only tests (`test_ui_shell.py`, `test_ui_round.py`, `test_ui_send.py`, `test_ui_api.py`); `test_home.py`'s AppTest part
- Tests: move the pure tests into `test_uploads.py`, `test_sendqueue.py`, `test_steps.py`, `test_format.py`

**Interfaces:**
- **`reports`:**
  - `round_report(conn, rid) -> list[dict]`, with the same columns as
    `REPORT_COLUMNS`
  - `round_counts` unchanged
  - `report_xlsx(rows: list[dict], columns: list[str]) -> bytes`
  - `student_history(...) -> list[dict]`
  - `message_log(...) -> list[dict]`
- **`secrets_store`:**
  - `load_secrets(conn) -> dict`: settings key `"secrets_enc"`, encrypted with
    Fernet; key = urlsafe-b64 of sha256(SECRET_KEY + "whatsapp")
  - `save_secrets(conn, d)`
  - The environment variables `WHATSAPP_PHONE_NUMBER_ID` / `WHATSAPP_ACCESS_TOKEN`
    override.
- **`sending.method`:**
  - `sending_method(conn)`
  - `remove_api_key(conn)`
  - `round_shapes(conn)`: moved from `settings_page`
- **`uploads`:** `prepare_upload`, `UploadPreview`, `column_map_problems`,
  `upload_warnings`, `FIELD_LABELS`; plus
  - `save_pending(conn, kind: str, filename: str, data: bytes) -> int`
  - `get_pending(conn, pid) -> tuple[str, str, bytes] | None`: (kind, filename,
    data)
  - `delete_pending(conn, pid)`
  - `purge_pending(conn, older_than_hours=24)`
  - Uses the new table `pending_uploads(id, kind, filename, data BLOB, created_at)`.
- **`sendqueue`:** `next_to_send`, `send_totals`, `missing_template`.
- **`steps`:** `Step`, `round_steps`.
- **`web.format`:** `bubble`, `chat`, `status_label`, `chip`,
  `whatsapp_link(url, kind, label) -> str`.
  - `link_kind` values: `"app"` (default; `"desktop"` is treated as `"app"`), `"web"`
    and `"wa.me"`
  - `outbox.phone_link` gains the `"app"` kind: `whatsapp://send?phone=…&text=…`

- [ ] **Step 1: Write the moved and new tests.** These include
  `test_report_xlsx_roundtrip`, `test_excel_merged_cells_without_pandas` (the old
  merged-header test passes unchanged), `test_secrets_encrypted_in_db` (the token
  text is not in `iterdump`) and `test_env_credentials_override`.
- [ ] **Step 2: Run** — expected: FAIL.
- [ ] **Step 3: Implement;** delete the Streamlit UI and its tests.
- [ ] **Step 4: Run the full suite** — expected: PASS.
- [ ] **Step 5: Commit** `refactor: drop Streamlit and pandas; move helpers into the engine`

---

### Task 3: Web skeleton — app, login, security, layout

**Files:**
- Create: `app.py`, `marksapp/web/main.py`, `marksapp/web/security.py`, `marksapp/web/render.py`, `marksapp/web/routes/auth.py`
- Create templates: `base.html`, `login.html`, `setup.html`
- Create: `public/static/app.css`, `public/static/app.js`
- Test: `tests/test_web_auth.py`, with the conftest fixture `client` (a TestClient on
  a temporary data dir)

**Interfaces:**
- **`create_app() -> FastAPI`:**
  - middleware: sessions (`SessionMiddleware`, `secret_key()`, `https_only=hosted()`,
    `max_age=43200`, `same_site="lax"`), security headers
  - `/static` mounted from `public/static`
- **`security`:**
  - `hosted() -> bool`
  - `secret_key() -> str`: environment variable; else a local generated key file in
    `data_dir()`
  - `setup_problems() -> list[str]`
  - `csrf_token(request) -> str`
  - `check_csrf(request, token)`: raises 403
  - `require_login`: a dependency that redirects to `/login`
  - `login_locked(conn) -> bool`, `record_failure(conn)`, `clear_failures(conn)`:
    settings key `"login_failures"` = a list of ISO times
- **`render(request, name, **ctx) -> HTMLResponse`:**
  - adds `user`, `csrf`, `flash`, `nav`
  - `flash(request, kind, text)`: kept in the session
- **Routes:**
  - `GET/POST /login`: first run sets the password, then a normal login
  - `POST /logout`
  - `GET /setup`: when setup is needed
- **Layout:** a top bar with the app name; content up to 760 px wide; a bottom tab bar
  on phones (Home, Round, Approve, Send, More), a sidebar from 900 px.

- [ ] **Step 1: Failing tests**

```python
def test_first_run_sets_password_then_home(client): ...      # GET / → /login; POST set → redirect to /
def test_wrong_password_and_lock(client): ...                 # 5 wrong → 6th even correct is locked
def test_post_without_session_changes_nothing(client, conn): ...  # POST /contacts/add without login → 303 /login, no student
def test_csrf_required(logged_in): ...                         # POST without token → 403
def test_hosted_without_database_shows_setup(monkeypatch, client): ...  # VERCEL=1 no TURSO → /setup text "Finish setup"
def test_security_headers(client): ...
```

- `test_first_run_sets_password_then_home`: `GET /` redirects to `/login`;
  setting the password there redirects to `/`.
- `test_wrong_password_and_lock`: after 5 wrong passwords, the 6th attempt is locked
  even with the right password.
- `test_post_without_session_changes_nothing`: `POST /contacts/add` without logging
  in gives 303 to `/login`, and no student is added.
- `test_csrf_required`: a logged-in POST without the token gets 403.
- `test_hosted_without_database_shows_setup`: with `VERCEL=1` and no Turso
  variables, `/setup` shows "Finish setup".

- [ ] **Step 2: Run** — expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — expected: PASS.
- [ ] **Step 5: Commit** `feat: web app skeleton with login, sessions, CSRF and phone-first layout`

---

### Task 4: Home and Contacts

**Files:**
- Create: `routes/home.py`, `routes/contacts.py`
- Create templates: `home.html`, `contacts.html`, `contacts_review.html`, `student_edit.html`
- Test: `tests/test_web_contacts.py`

**Routes:**
- `GET /`: the steps.
- `GET /contacts?q=&inactive=`: list, search, shared/foreign confirmations, add form.
- `POST /contacts/upload`: saves a pending upload, then redirects to
  `/contacts/review/{pid}`.
- `GET /contacts/review/{pid}`: column choices (with remembered columns), first rows,
  the diff summary.
- `POST /contacts/review/{pid}/apply`: `apply_contact_diff`, saves the columns,
  deletes the pending upload.
- `POST /contacts/shared/confirm` (phone), `POST /contacts/foreign/{sid}/confirm`.
- `POST /contacts/add`.
- `GET/POST /contacts/{sid}/edit`.

- [ ] **Step 1: Failing tests:** upload the fixture contacts, then review shows
  "8 rows", "New students 8" and the bad number; apply gives 8 students; a shared
  confirmation clears; a foreign confirmation clears; editing a phone to `"123"`
  shows the error and keeps the old number; the home page shows "students to
  confirm" after a seeded round.
- [ ] **Step 2–4: Run, implement, run.**
- [ ] **Step 5: Commit** `feat: web Home and Contacts`

---

### Task 5: New round

**Files:** `routes/rounds.py`, templates `round.html` and `round_review.html`. Test:
`tests/test_web_round.py`.

**Routes:**
- `GET /round`: the current open round or "Start a round", its files with remove, and
  warnings.
- `POST /round/start`.
- `POST /round/{rid}/upload`: pending upload (kind `"marks"`), then
  `/round/{rid}/review/{pid}`.
- `GET /round/{rid}/review/{pid}`: `prepare_upload`; exam name fields; max marks;
  first 5 rows; unreadable rows; warnings; duplicate warning with a replace tick;
  manual columns (prefilled) with `column_map_problems`.
- `POST /round/{rid}/review/{pid}/add`: `add_exam` (`RoundLocked` → flash), saves
  the layout when columns were chosen by hand.
- `POST /round/exam/{eid}/remove`.

- [ ] **Step 1: Failing tests:**
  - upload the xlsx fixture → the review shows "8 students read" and
    "Advance Exam - 4" → add → the round lists it
  - a duplicate upload shows the warning, and Add needs replace
  - `test_upload_ignores_content_type` (upload with content type
    `application/octet-stream`)
  - a scanned PDF shows the OCR message
  - manual mapping with two fields on one column shows the problem
- [ ] **Step 2–4.**
- [ ] **Step 5: Commit** `feat: web New round with upload review`

---

### Task 6: Needs attention

**Files:** `routes/attention.py`, template `attention.html`. Test:
`tests/test_web_attention.py`.

**Routes:**
- `GET /attention?round=`
- `POST /attention/links`: form fields `link_<stud_id>` = `"yes"` | `"no"` |
  `"decide"` | `"not_mine"` | `<student_id>`.
- `POST /attention/accept-name`: `student_id`, `name`.
- `POST /attention/total`: `mark_row_id`, `choice`.
- `POST /attention/marks`: `mark_row_id`, `maths`, `physics`, `chemistry`.
- `POST /attention/ignore`: `stud_id`, `name`.
- `POST /attention/unignore`.
- `POST /attention/link`: `stud_id`, `student_id`, `confirm=yes` required.

- [ ] **Step 1: Failing tests:**
  - saving links with the defaults links the 6 exact matches
  - linking a not-found row without `confirm` is refused
  - a total choice clears the mismatch
  - absent and duplicate-row hints are shown
- [ ] **Step 2–4.**
- [ ] **Step 5: Commit** `feat: web Needs attention`

---

### Task 7: Preview & approve

**Files:** `routes/preview.py`, templates `preview.html` and `preview_student.html`.
Test: `tests/test_web_preview.py`.

**Routes:**
- `GET /preview?round=`: drops stale approvals with a notice; a status list; an
  approve-all-ready button.
- `POST /preview/approve-ready`.
- `GET /preview/{rid}/student/{sid}`: bubble, problems, actions.
- `POST /preview/{rid}/student/{sid}/approve`: `allow_review` only when not blocking.
- `POST /preview/{rid}/student/{sid}/skip`.

- [ ] **Step 1: Failing tests:**
  - approve ready approves exactly the ready students
  - a blocked student's approve is refused
  - a format change → the notice "approvals were cleared"
  - the student page contains `wa-bubble`
- [ ] **Step 2–4.**
- [ ] **Step 5: Commit** `feat: web Preview & approve`

---

### Task 8: Send

**Files:** `routes/send.py`, template `send.html`. Test: `tests/test_web_send.py`.

**Routes:**
- `GET /send?round=&only=failed`: method chip, progress, the card or done, the
  unknown list, the already-sent list, and for the API a template line plus buttons.
- `POST /send/{mid}/sent | failed | skip`: acts only on that message id; on a
  `ValueError` → flash.
- `POST /send/{rid}/api-batch`: up to 8 messages per request (`BATCH = 8`). Responds
  with a page that auto-submits the next batch while approved messages remain and
  there was no stop.
- `POST /send/{mid}/arrived`, `POST /send/{mid}/again` (`confirm=yes`).
- Query `phone=1` = "send from my own WhatsApp instead".

- [ ] **Step 1: Failing tests:**
  - `test_double_tap_sent_marks_only_that_message`: POST `/send/{mid}/sent` twice
    → the second is flashed "Cannot go from sent", and the other messages stay
    approved
  - the card link is `whatsapp://send?phone=91`
  - `test_api_send_is_batched`: 10 approved + FakeSession; one batch → 8 accepted,
    2 approved, and the page auto-continues
  - the unknown list is shown in phone mode
  - no template → info + phone card
- [ ] **Step 2–4.**
- [ ] **Step 5: Commit** `feat: web Send with own-WhatsApp and batched API`

---

### Task 9: Reports and Settings

**Files:** `routes/reports.py`, `routes/settings.py`, templates `reports.html` and
`settings.html`. Test: `tests/test_web_reports_settings.py`.

**Routes:**
- `GET /reports?round=&student=`
- `GET /reports/{rid}.xlsx`
- `GET /settings`
- `POST /settings/message`: validated by rendering a sample; on an error, flash and
  save nothing.
- `POST /settings/link`.
- `POST /settings/rules`.
- `POST /settings/password`: needs the current password.
- `POST /settings/api` (token never echoed back).
- `POST /settings/api/remove`.

- [ ] **Step 1: Failing tests:**
  - the xlsx download opens with openpyxl and has a header plus rows
  - a bad template is rejected
  - the token is not in the HTML after saving and the last 4 characters are shown
  - remove key → method `"phone"`
  - a password change needs the current password
- [ ] **Step 2–4.**
- [ ] **Step 5: Commit** `feat: web Reports and Settings`

---

### Task 10: Vercel config, README, end-to-end and live check

**Files:**
- Create: `.python-version`, `.vercelignore`, `requirements-ocr.txt`
- Modify: `requirements*.txt`, `README.md`
- Test: `tests/test_web_end_to_end.py`

- [ ] **Step 1: End-to-end test through TestClient:** set the password → upload
  contacts → confirm the shared number → start a round → upload Advance xlsx and
  Mains pdf → save links → approve ready → send each via `/send/{mid}/sent` → the
  report counts are all sent. Every message body matches its own student's fixture
  marks.
- [ ] **Step 2: Run the whole suite on SQLite and on `turso dev`.**
- [ ] **Step 3: Import check:** `python -c "import app; print(app.app)"` with only
  `requirements.txt` installed in a fresh 3.12 venv; this is what Vercel does.
- [ ] **Step 4: Live check.**
  - Run `uvicorn app:app` with `TURSO_DATABASE_URL` set to `turso dev`.
  - Drive it with Playwright using the iPhone 15 device profile, through a full
    round.
  - Screenshots of each page. Expected: no sideways scroll
    (`document.documentElement.scrollWidth <= innerWidth`), no server errors.
- [ ] **Step 5: README:** Vercel setup (Turso, `SECRET_KEY`), running on the Mac, and
  iPhone use (add to Home Screen).
- [ ] **Step 6: Commit** `docs+test: Vercel setup, end-to-end web test`
