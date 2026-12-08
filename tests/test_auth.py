from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from app import reset_email
from app.main import create_app

EMAIL = "rokib@example.com"
PASSWORD = "old passport pencil case"
NEW_PASSWORD = "new passport pencil case"


def post(client, path, **data):
    return client.post(
        path, data=data, headers={"Origin": str(client.base_url)}, follow_redirects=False,
    )


def register(client):
    result = post(client, "/register", email="Rokib@EXAMPLE.com", password=PASSWORD, role="ADMIN")
    assert result.status_code == 303
    assert result.headers["Location"] == "/login?registered=1"


def login(client, password=PASSWORD):
    return post(client, "/login", email=EMAIL, password=password)


def request_reset(client, monkeypatch):
    sent = []
    monkeypatch.setattr(reset_email, "send_reset_email", lambda settings, recipient, url: sent.append((recipient, url)))
    response = post(client, "/forgot-password", email=EMAIL)
    missing = post(client, "/forgot-password", email="absent@example.com")
    assert response.status_code == missing.status_code == 202
    assert response.text == missing.text
    assert len(sent) == 1
    recipient, url = sent[0]
    assert recipient == EMAIL
    parts = urlsplit(url)
    assert parts.path == "/reset-password" and not parts.query
    return parse_qs(parts.fragment)["token"][0]


def test_register_login_logout_and_role(client, settings, sample_option):
    assert client.get("/", follow_redirects=False).headers["Location"] == "/login"
    for path in ("/register", "/login", "/forgot-password", "/reset-password"):
        assert client.get(path).headers["Cache-Control"] == "no-store"
    assert client.get("/api/print-options").status_code == 401
    register(client)
    register(client)
    accounts = client.app.state.auth_store
    with accounts.connection() as db:
        account = db.execute("SELECT email, password_hash, role FROM users").fetchone()
        assert account["email"] == EMAIL
        assert account["password_hash"].startswith("$argon2id$")
        assert PASSWORD not in account["password_hash"]
        assert account["role"] == "USER"

    assert login(client, "wrong password").status_code == 401
    result = login(client)
    assert result.status_code == 303
    assert "HttpOnly" in result.headers["Set-Cookie"] and "SameSite=lax" in result.headers["Set-Cookie"]
    token = result.cookies[settings.cookie_name]
    assert client.get("/").status_code == 200
    assert client.get("/api/auth/me").json()["role"] == "USER"
    assert client.get("/api/print-options").status_code == 200
    assert client.post(
        "/api/print-options", json=sample_option, headers={"Origin": settings.origin},
    ).status_code == 403

    result = post(client, "/logout")
    assert result.status_code == 303 and result.headers["Location"] == "/login"
    assert settings.cookie_name not in client.cookies
    assert client.get("/api/auth/me", headers={"Cookie": f"{settings.cookie_name}={token}"}).status_code == 401


def test_csrf_checks_on_login_logout_and_api_writes(client, settings, sample_order):
    register(client)
    origin = {"Origin": "https://unrelated.example"}
    assert client.post("/login", data={"email": EMAIL, "password": PASSWORD}, headers=origin).status_code == 403
    assert login(client).status_code == 303
    assert client.post("/logout", headers=origin).status_code == 403
    assert client.post("/api/orders", json=sample_order).status_code == 403
    assert client.post("/api/orders", json=sample_order, headers=origin).status_code == 403
    assert client.post("/api/orders", json=sample_order, headers={"Origin": settings.origin}).status_code == 201


def test_secure_cookie_and_previous_session_rotation(settings):
    https = replace(settings, origin="https://campusprint.example.com")
    with TestClient(create_app(auth_settings=https), base_url=https.origin) as client:
        register(client)
        initial = login(client)
        assert "Secure" in initial.headers["Set-Cookie"]
        old_token = initial.cookies[https.cookie_name]
        next_token = login(client).cookies[https.cookie_name]
        assert old_token != next_token
        with TestClient(create_app(auth_settings=https), base_url=https.origin) as restarted:
            cookie = lambda token: {"Cookie": f"{https.cookie_name}={token}"}
            assert restarted.get("/api/auth/me", headers=cookie(old_token)).status_code == 401
            assert restarted.get("/api/auth/me", headers=cookie(next_token)).status_code == 200


def test_password_reset_is_single_use_and_revokes_sessions(client, settings, monkeypatch):
    register(client)
    old = login(client).cookies[settings.cookie_name]
    token = request_reset(client, monkeypatch)
    with client.app.state.auth_store.connection() as db:
        saved = db.execute("SELECT reset_token_hash FROM users").fetchone()["reset_token_hash"]
        assert saved and saved != token

    assert post(client, "/reset-password", token=token, password=NEW_PASSWORD, confirm="different").status_code == 422
    payload = {"token": token, "password": NEW_PASSWORD, "confirm": NEW_PASSWORD}
    response = post(client, "/reset-password", **payload)
    assert response.status_code == 303 and response.headers["Location"] == "/login?reset=1"
    assert post(client, "/reset-password", **payload).status_code == 400
    assert client.get("/api/auth/me", headers={"Cookie": f"{settings.cookie_name}={old}"}).status_code == 401
    assert login(client).status_code == 401
    assert login(client, NEW_PASSWORD).status_code == 303


def test_expired_reset_and_login_throttling(client, monkeypatch):
    register(client)
    token = request_reset(client, monkeypatch)
    with client.app.state.auth_store.connection() as db:
        db.execute("UPDATE users SET reset_expiry = 0")
    assert post(client, "/reset-password", token=token, password=NEW_PASSWORD, confirm=NEW_PASSWORD).status_code == 400
    for _ in range(10):
        assert login(client, "wrong password").status_code == 401
    assert login(client).status_code == 429
