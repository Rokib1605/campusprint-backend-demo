"""A zero-Postman demo: run `python -m scripts.demo`."""
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.auth_config import AuthSettings
from app.main import create_app


def display(label, response):
    print(f"{label:36s} HTTP {response.status_code}")
    return response


def login(client, settings, email, role="USER"):
    password = token_urlsafe(32)
    client.app.state.auth_store.create_user(email, password, role=role)
    auth_origin = {"Origin": settings.origin}
    response = display(f"POST /login ({role})", client.post(
        "/login", data={"email": email, "password": password}, headers=auth_origin, follow_redirects=False,
    ))
    assert response.status_code == 303
    token = response.cookies[settings.cookie_name]
    client.cookies.clear()
    return {**auth_origin, "Cookie": f"{settings.cookie_name}={token}"}


def run():
    with TemporaryDirectory() as directory:
        settings = AuthSettings(database=Path(directory) / "auth.sqlite3", session_secret=token_urlsafe(32))
        with TestClient(create_app(auth_settings=settings), base_url=settings.origin) as client:
            run_requests(client, settings)
    print("\nSee full automated checks: python -m pytest -v")


def run_requests(client, settings):
    admin = login(client, settings, "admin@example.com", "ADMIN")
    student = login(client, settings, "student1605@example.com")
    other = login(client, settings, "student1609@example.com")
    option = display("POST create PRINT option", client.post("/api/print-options", headers=admin, json={
        "code": "COLOR_A4", "name": "Color A4", "category": "PRINT", "unit_price_bdt": 8
    })).json()["data"]["id"]
    display("GET print option", client.get(f"/api/print-options/{option}", headers=admin))
    display("PUT replace print option", client.put(f"/api/print-options/{option}", headers=admin, json={
        "code": "COLOR_A4", "name": "Color Premium", "category": "PRINT", "unit_price_bdt": 10
    }))
    display("PATCH print option", client.patch(f"/api/print-options/{option}", headers=admin, json={"available": False}))
    display("DELETE print option", client.delete(f"/api/print-options/{option}", headers=admin))
    display("GET after delete (404)", client.get(f"/api/print-options/{option}", headers=admin))

    data = {"document_name": "assignment.pdf", "pages": 20, "copies": 2, "print_option_id": 1, "binding_option_id": 2}
    order_res = display("POST create order", client.post("/api/orders", headers=student, json=data))
    order = order_res.json()["data"]["id"]
    print("  Total quote:", order_res.json()["data"]["total_price_bdt"], "BDT (expected 150)")
    display("GET own order", client.get(f"/api/orders/{order}", headers=student))
    display("GET other's order (403)", client.get(f"/api/orders/{order}", headers=other))
    display("PATCH order copies", client.patch(f"/api/orders/{order}", headers=student, json={"copies": 3}))
    display("POST invalid copies (422)", client.post("/api/orders", headers=student, json={**data, "copies": 0}))
    display("DELETE draft order", client.delete(f"/api/orders/{order}", headers=student))
    display("GET deleted order (404)", client.get(f"/api/orders/{order}", headers=student))



if __name__ == "__main__":
    run()
