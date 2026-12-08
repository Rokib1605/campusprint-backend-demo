from base64 import urlsafe_b64encode
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth import ACCESS_AUDIENCE, sign_token
from app.main import create_app
from app.oauth import CALLBACK_PATH, TOKEN_URL, USER_URL


def test_password_login_and_server_assigned_roles(client, student, admin, sample_option):
    assert client.get("/api/auth/me", headers=student).json() == {
        "id": "student-1605", "role": "STUDENT",
    }
    assert client.post("/api/print-options", headers=student, json=sample_option).status_code == 403
    assert client.post("/api/print-options", headers=admin, json=sample_option).status_code == 201
    assert client.post("/api/auth/login", json={"user_id": "admin-01", "password": "wrong"}).status_code == 401
    assert client.post(
        "/api/auth/login", json={"user_id": "student-1605", "password": "ignored", "role": "ADMIN"},
    ).status_code == 422


def test_bearer_rejects_bad_signature_expired_and_wrong_audience(client, auth_settings):
    claims = {"sub": "admin-01"}
    wrong_key = replace(auth_settings, jwt_secret="a-different-key-for-invalid-token-tests")
    invalid_tokens = [
        sign_token(wrong_key, ACCESS_AUDIENCE, timedelta(minutes=1), claims),
        sign_token(auth_settings, ACCESS_AUDIENCE, timedelta(seconds=-1), claims),
        sign_token(auth_settings, "different-audience", timedelta(minutes=1), claims),
    ]

    for token in invalid_tokens:
        response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"


def test_github_oauth_requires_configuration(client):
    assert client.get("/api/auth/github/login", follow_redirects=False).status_code == 503


@pytest.fixture
def oauth_client(auth_settings):
    settings = replace(auth_settings, github_client_id="test-client", github_client_secret="test-secret")
    with TestClient(create_app(auth_settings=settings), base_url="http://127.0.0.1:8000") as client:
        yield client


def test_github_oauth_exchanges_code_and_issues_student_token(oauth_client, monkeypatch, sample_option):
    start = oauth_client.get("/api/auth/github/login", follow_redirects=False)
    assert start.status_code == 302
    assert "HttpOnly" in start.headers["Set-Cookie"]
    authorization_url = urlsplit(start.headers["Location"])
    assert authorization_url.hostname == "github.com"
    params = parse_qs(authorization_url.query)
    assert params["code_challenge_method"] == ["S256"]
    assert params["redirect_uri"] == [f"http://127.0.0.1:8000{CALLBACK_PATH}"]

    requests = []

    def github(request):
        requests.append(str(request.url))
        if request.url == TOKEN_URL:
            data = parse_qs(request.content.decode())
            assert data["code"] == ["provider-code"]
            assert data["client_secret"] == ["test-secret"]
            assert data["redirect_uri"] == params["redirect_uri"]
            verifier = data["code_verifier"][0]
            challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).rstrip(b"=").decode()
            assert params["code_challenge"] == [challenge]
            return httpx.Response(200, json={"access_token": "provider-token"})
        assert request.url == USER_URL
        assert request.headers["Authorization"] == "Bearer provider-token"
        return httpx.Response(200, json={"id": 12345, "login": "admin-01"})

    async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: async_client(transport=httpx.MockTransport(github), **kwargs))

    login_params = {"state": params["state"][0], "code": "provider-code"}
    assert oauth_client.get(CALLBACK_PATH, params={**login_params, "state": "wrong"}).status_code == 400
    assert not requests

    response = oauth_client.get(CALLBACK_PATH, params=login_params)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert requests == [TOKEN_URL, USER_URL]
    assert "provider-token" not in response.text
    token = response.json()
    assert token["user"] == {"id": "github:12345", "role": "STUDENT"}
    headers = {"Authorization": f"Bearer {token['access_token']}"}
    assert oauth_client.get("/api/auth/me", headers=headers).json() == token["user"]
    assert oauth_client.post("/api/print-options", headers=headers, json=sample_option).status_code == 403
    assert oauth_client.get(CALLBACK_PATH, params=login_params).status_code == 400
