# Online, iPhone-Ready Web App on Vercel — Design

Date: 2026-12-31
Status: **Approved by the owner ("Go ahead")**
Builds on: `2026-11-19-student-marks-whatsapp-design.md` and
`2026-11-25-ui-upgrade-no-api-design.md`. All of their safety rules still apply.

## 1. Intent

The owner wants three things:

1. The app **online on Vercel**.
2. **A neat, clean interface.**
3. **Comfortable use on an iPhone**, as well as on the Mac.

Vercel can't run Streamlit: it needs a long-running server with a live connection,
and Vercel only runs short functions. So the screens are rebuilt as a regular web
app. The engine stays as it is: reading files, matching, marks checks, approvals,
the send checks, and choosing between the API and the owner's own WhatsApp.

## 2. Terms the owner agreed to

- The data moves to an online database: **Turso**, added from inside Vercel
  (**Storage → Turso**). The students' marks and parents' numbers are then stored
  with Vercel and Turso.
- **Scanned PDFs can't be read online**, because there is no OCR on Vercel. Excel,
  CSV and text PDFs work.
- **A stronger login**, because the app is on the internet.
- Vercel's free (Hobby) plan is for non-commercial use. A paid institute may need
  Pro. That is the owner's call, outside the code.

## 3. Goals, non-goals, anti-goals

**Goals**

- **Every screen works on an iPhone first:**
  - a single column with large tap targets
  - a bottom tab bar on the phone, a sidebar on wider screens
  - no sideways scrolling
- **On the iPhone, "Open in WhatsApp" opens the WhatsApp app** with the message typed
  (`whatsapp://send`). The same link opens the WhatsApp desktop app on the Mac.
- **The same workflow as now:** Home, Contacts, New round, Needs attention,
  Preview & approve, Send, Reports, Settings.
- **Deployed from GitHub by Vercel's existing connection,** with no manual steps
  beyond adding the database and one secret.
- **Still runs on the Mac** with a local database: `uvicorn app:app`.

**Non-goals**

- Native iOS app.
- Several user accounts.
- OCR online.
- Delivered/read ticks.

**Anti-goals: a failure even if it looks good**

- Any weakening of the safety checks:
  - approval
  - the hash check at send time
  - shared and foreign number confirmation
  - "fuzzy never links"
  - every row visible
- Data written to a place that disappears: Vercel's own disk is temporary.
- Anyone reaching data without the password.
- A request that can change data without the owner's session (CSRF).

## 4. Approaches (chosen in conversation)

| | Approach | Trade-off |
|---|---|---|
| A | Keep Streamlit, host on Railway/Render/Fly with storage | Small change, but the Streamlit look stays and Vercel isn't used. |
| **B** | **Rebuild the screens as a web app on Vercel** *(chosen)* | Big rebuild. A clean, phone-first UI and Vercel hosting. Needs an online database; no OCR online. |
| C | Stay on the Mac | Free and most private, but not usable from the iPhone. |

## 5. Design

### 5.1 Stack

- **FastAPI with server-rendered Jinja2 pages, plain CSS and a little JavaScript.**
  There is no build step, and every action is an HTML form (POST → redirect → GET).
- **`app.py` exports `app`,** which is what Vercel's Python runtime looks for (it was
  the cause of the earlier build error).
- **The Streamlit screens are removed.** Their pure helpers move into the new web
  package with their tests.
- **pandas is no longer used:**
  - Excel is read with openpyxl/xlrd
  - reports are lists of rows, written to Excel with openpyxl
- **Production requirements:** fastapi, jinja2, python-multipart, itsdangerous,
  libsql, openpyxl, xlrd, pdfplumber, rapidfuzz, requests, cryptography.
- **OCR stays possible on the Mac** through an optional `requirements-ocr.txt`.

### 5.2 Database

- `db.connect()`:
  - **with `TURSO_DATABASE_URL`** (+ `TURSO_AUTH_TOKEN`) set: the Turso remote
    database (libsql client)
  - **otherwise:** the local SQLite file as now
- **A small adapter** gives libsql the parts of sqlite3 the engine uses:
  - named rows: `row["col"]`, `row[0]`, `keys()`, `tuple(row)`
  - execute / executemany / executescript
  - `with conn:` transactions, `in_transaction`, `rowcount`, `lastrowid`
- **Proven by running the whole test suite against a real libSQL server** (`turso
  dev`) as well as SQLite.
- **On Vercel without a database:** the app shows a "Finish setup" page instead of
  running on temporary disk.
- **Uploaded files waiting for confirmation** are kept in a `pending_uploads` table,
  not on disk.

### 5.3 Login and security

- **One owner password,** with the existing scrypt hash.
- **Session:** a signed, HTTP-only cookie (`SameSite=Lax`; `Secure` online) that
  lasts 12 hours.
- **`SECRET_KEY`:** required online, where the setup page asks for it. Generated and
  stored locally on the Mac.
- **Login lock:** after 5 wrong passwords within 15 minutes, login is locked for
  15 minutes.
- **CSRF:** every form carries the session's token, and every POST checks it.
- **WhatsApp API credentials:**
  - the environment variables `WHATSAPP_PHONE_NUMBER_ID` / `WHATSAPP_ACCESS_TOKEN`
    win when set
  - otherwise they're entered in Settings and stored **encrypted** in the database,
    with a key derived from `SECRET_KEY`
  - never shown again after saving
- **Security headers:** `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` and
  `X-Content-Type-Options: nosniff`.

### 5.4 Screens (phone-first)

The same pages and actions as the current app, laid out for a narrow screen:

- **Home:** the five round steps as tappable cards.
- **Contacts:**
  - the student list with search
  - upload → review changes → apply
  - confirmations for shared and foreign numbers
  - add and edit a student
- **New round:**
  - start a round
  - upload a file → preview (exam name, max marks, first rows, unreadable rows,
    duplicate warning, column choice) → add
  - the files in the round, with remove
- **Needs attention:** confirm links, name differences, marks to fix, everything
  else, not found (ignore or link with confirmation), not in any file, ignored
  (undo), unreadable rows.
- **Preview & approve:**
  - a list with status labels
  - Approve all Ready
  - each student's page with the WhatsApp bubble, problems, and Approve / Approve
    after checking / Skip
- **Send:**
  - progress
  - **own WhatsApp:** one student per card, with **Open in WhatsApp**, **✅ Sent — next**,
    Couldn't send and Skip
  - **API:** used when credentials exist; sends in small batches that continue
    automatically; with an "own WhatsApp instead" switch
  - the Unknown — check list and the already-sent list
- **Reports:** counts, the delivery table, an Excel download, student history, the
  activity log.
- **Settings:** message format with a bubble preview, how WhatsApp opens, exam names,
  password, WhatsApp API.

### 5.5 "Open in WhatsApp"

- **Default "WhatsApp app":** `whatsapp://send?phone=…&text=…`. It opens WhatsApp on
  the iPhone, and the desktop app on the Mac.
- **Other options:** WhatsApp Web (a new tab per student) and the `wa.me` link.

### 5.6 Deployment

- **Vercel builds from GitHub as it does now.**
- **The owner does two things:**
  1. In Vercel: **Storage → Create → Turso**, connected to the project. This sets
     `TURSO_DATABASE_URL` / `TURSO_AUTH_TOKEN`.
  2. Add a `SECRET_KEY` (any long random text; the setup page shows one to copy) in
     **Settings → Environment Variables**, then redeploy.
- **`.python-version`:** 3.12.
- **`.vercelignore`:** keeps tests and docs out of the deployment.

## 6. Left to the builder

- Exact CSS, icons and wording.
- How batches continue automatically.
- How old pending uploads are cleaned up.

## 7. Calls made without the owner (check these)

- **Streamlit is removed.** The web app is the only interface, online or on the Mac.
- **The WhatsApp app link is the default,** because it suits both the iPhone and the
  Mac.
- **API credentials can come from Vercel environment variables,** or from Settings,
  stored encrypted.
- **Login locks for 15 minutes** after 5 wrong passwords.
