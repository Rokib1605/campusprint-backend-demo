import pytest
from fastapi.testclient import TestClient

from app.auth import AuthSettings, USERS
from app.main import create_app
from app.storage import MemoryStore


@pytest.fixture
def auth_settings():
    return AuthSettings(
        jwt_secret="test-signing-key-used-only-by-pytest",
        passwords={user_id: f"test-password-for-{user_id}" for user_id in USERS},
    )


@pytest.fixture
def client(auth_settings):
    with TestClient(create_app(MemoryStore.seeded(), auth_settings=auth_settings)) as api:
        yield api


@pytest.fixture
def login_as(client, auth_settings):
    def login(user_id):
        credentials = {"user_id": user_id, "password": auth_settings.passwords[user_id]}
        response = client.post("/api/auth/login", json=credentials)
        assert response.status_code == 200
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return login


@pytest.fixture
def admin(login_as):
    return login_as("admin-01")


@pytest.fixture
def student(login_as):
    return login_as("student-1605")


@pytest.fixture
def other_student(login_as):
    return login_as("student-1609")


@pytest.fixture
def staff(login_as):
    return login_as("staff-01")


@pytest.fixture
def sample_option():
    return {"code": "COLOR_A4", "name": "Color A4", "category": "PRINT", "unit_price_bdt": 8, "available": True}


@pytest.fixture
def sample_order():
    return {"document_name": "assignment.pdf", "pages": 20, "copies": 2, "print_option_id": 1, "binding_option_id": 2}
