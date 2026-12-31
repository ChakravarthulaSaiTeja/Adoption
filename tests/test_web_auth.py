from tests.web import csrf_of, post


def test_first_run_sets_password_then_home(client):
    r = client.get("/")
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    page = client.get("/login")
    assert "Create your password" in page.text
    r = client.post("/login", data={"csrf": csrf_of(page.text), "password": "correct horse",
                                    "password2": "correct horse"})
    assert r.status_code == 303 and r.headers["location"] == "/"
    home = client.get("/")
    assert home.status_code == 200 and "Home" in home.text


def test_short_or_mismatched_password_rejected(client):
    page = client.get("/login")
    r = client.post("/login", data={"csrf": csrf_of(page.text), "password": "short", "password2": "short"})
    assert r.status_code == 200 and "at least 8" in r.text
    r = client.post("/login", data={"csrf": csrf_of(page.text), "password": "correct horse",
                                    "password2": "different one"})
    assert "do not match" in r.text and client.get("/").status_code == 303


def test_wrong_password_and_lock(logged_in):
    c = logged_in
    post(c, "/logout")
    for _ in range(5):
        page = c.get("/login")
        r = c.post("/login", data={"csrf": csrf_of(page.text), "password": "wrong password"})
        assert "Wrong password" in r.text or "locked" in r.text
    page = c.get("/login")
    r = c.post("/login", data={"csrf": csrf_of(page.text), "password": "correct horse"})
    assert "locked" in r.text and c.get("/").status_code == 303


def test_post_without_session_changes_nothing(client, conn):
    page = client.get("/login")
    r = client.post("/contacts/add", data={"csrf": csrf_of(page.text), "name": "Intruder",
                                           "phone": "9876543210"})
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    assert conn.execute("select count(*) from students").fetchone()[0] == 0


def test_csrf_required(logged_in):
    r = logged_in.post("/logout", data={})
    assert r.status_code == 403
    assert logged_in.get("/").status_code == 200  # still logged in


def test_logout(logged_in):
    r = post(logged_in, "/logout")
    assert r.status_code == 303 and logged_in.get("/").status_code == 303


def test_hosted_without_database_shows_setup(client, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    r = client.get("/")
    assert r.status_code == 303 and r.headers["location"] == "/setup"
    page = client.get("/setup")
    assert "Finish setup" in page.text and "Turso" in page.text and "SECRET_KEY" in page.text


def test_security_headers(client):
    r = client.get("/login")
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "no-store" in r.headers["cache-control"]


def test_phone_friendly_page(client):
    page = client.get("/login").text
    assert 'name="viewport"' in page and "width=device-width" in page
    assert client.get("/static/app.css").status_code == 200
