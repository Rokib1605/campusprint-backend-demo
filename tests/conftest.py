import pytest
from fastapi.testclient import TestClient

from app.auth_config import AuthSettings
from app.main import create_app

PASSWORD = "classroom-password-for-tests"


@pytest.fixture
def settings(tmp_path):
    return AuthSettings(
        database=tmp_path / "auth.sqlite3",
        session_secret="test-secret-for-campusprint-integration",
        smtp_host="smtp.example.com",
        smtp_from="CampusPrint <campusprint@example.com>",
    )


@pytest.fixture
def client(settings):
    with TestClient(create_app(auth_settings=settings), base_url=settings.origin) as api:
        yield api


@pytest.fixture
def login_as(client, settings):
    def login(email, role="USER"):
        assert client.app.state.auth_store.create_user(email, PASSWORD, role=role)
        response = client.post(
            "/login", data={"email": email, "password": PASSWORD}, headers={"Origin": settings.origin},
            follow_redirects=False,
        )
        assert response.status_code == 303
        token = response.cookies[settings.cookie_name]
        client.cookies.clear()
        return {"Cookie": f"{settings.cookie_name}={token}", "Origin": settings.origin}

    return login


@pytest.fixture
def admin(login_as):
    return login_as("admin@example.com", role="ADMIN")


@pytest.fixture
def student(login_as):
    return login_as("student1605@example.com")


@pytest.fixture
def other_student(login_as):
    return login_as("student1609@example.com")


@pytest.fixture
def sample_option():
    return {"code": "COLOR_A4", "name": "Color A4", "category": "PRINT", "unit_price_bdt": 8, "available": True}


@pytest.fixture
def sample_order():
    return {"document_name": "assignment.pdf", "pages": 20, "copies": 2, "print_option_id": 1, "binding_option_id": 2}
