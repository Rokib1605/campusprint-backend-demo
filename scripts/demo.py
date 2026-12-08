"""A zero-Postman demo: run `python -m scripts.demo`."""
from secrets import token_urlsafe

from fastapi.testclient import TestClient

from app.auth import AuthSettings
from app.main import create_app


def display(label, response):
    print(f"{label:36s} HTTP {response.status_code}")
    return response


def login(client, user_id, password):
    response = display(f"POST login as {user_id}", client.post("/api/auth/login", json={
        "user_id": user_id, "password": password,
    }))
    response.raise_for_status()
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def run():
    passwords = {user_id: token_urlsafe(32) for user_id in ("admin-01", "student-1605", "student-1609")}
    settings = AuthSettings(jwt_secret=token_urlsafe(32), passwords=passwords)
    with TestClient(create_app(auth_settings=settings)) as client:
        admin = login(client, "admin-01", passwords["admin-01"])
        student = login(client, "student-1605", passwords["student-1605"])
        other = login(client, "student-1609", passwords["student-1609"])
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
    print("\nSee full automated checks: pytest -v")


if __name__ == "__main__":
    run()
