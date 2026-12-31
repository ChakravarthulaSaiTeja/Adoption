from marksapp.secrets_store import load_secrets, save_secrets
from marksapp.sending.method import remove_api_key, sending_method
from marksapp.settings import get_setting, set_setting


def test_phone_without_key(conn):
    assert sending_method(conn) == "phone"


def test_api_with_key(conn):
    save_secrets(conn, {"phone_number_id": "1", "access_token": "T"})
    assert sending_method(conn) == "api"


def test_key_without_phone_number_id_is_phone(conn):
    save_secrets(conn, {"access_token": "T"})
    assert sending_method(conn) == "phone"


def test_enabled_flag_ignored(conn):
    api = get_setting(conn, "api")
    api["enabled"] = True
    set_setting(conn, "api", api)
    assert sending_method(conn) == "phone"


def test_remove_key(conn):
    save_secrets(conn, {"phone_number_id": "1", "access_token": "T"})
    remove_api_key(conn)
    assert sending_method(conn) == "phone" and load_secrets(conn) == {"phone_number_id": "1"}


def test_env_credentials_override(conn, monkeypatch):
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "envpn")
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "envtok")
    assert load_secrets(conn)["access_token"] == "envtok" and sending_method(conn) == "api"


def test_secret_key_from_env_or_generated(tmp_path, monkeypatch):
    from marksapp.appsecret import secret_key
    monkeypatch.setenv("MARKSAPP_DATA_DIR", str(tmp_path / "d"))
    monkeypatch.delenv("SECRET_KEY", raising=False)
    first = secret_key()
    assert len(first) >= 40 and secret_key() == first  # generated once, then kept
    monkeypatch.setenv("SECRET_KEY", "from-vercel-settings")
    assert secret_key() == "from-vercel-settings"
