from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.core.security import init_firebase
from app.main import app


def test_requires_token():
    response = TestClient(app).get("/api/v1/users/me")
    assert response.status_code == 401


def test_rejects_invalid_token():
    init_firebase()
    response = TestClient(app).get(
        "/api/v1/users/me", headers={"Authorization": "Bearer not-a-jwt"}
    )
    assert response.status_code == 401


def test_get_me_creates_profile(client, user_repository):
    response = client.get("/api/v1/users/me")

    assert response.status_code == 200
    body = response.json()
    assert body["uid"] == "user-1"
    assert body["email"] == "user1@example.com"
    assert body["display_name"] == "User One"
    assert "user-1" in user_repository.users


def test_update_me(client):
    response = client.patch(
        "/api/v1/users/me",
        json={"username": "user.one", "preferences": {"dark_mode": True, "notifications": False}},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["username"] == "user.one"
    assert body["preferences"]["dark_mode"] is True


def test_update_me_rejects_invalid_username(client):
    response = client.patch("/api/v1/users/me", json={"username": "ab"})
    assert response.status_code == 422


def test_update_me_rejects_taken_username(client, user_repository):
    now = datetime.now(UTC)
    user_repository.users["user-2"] = {
        "_id": "user-2",
        "username": "taken.name",
        "created_at": now,
        "updated_at": now,
    }

    response = client.patch("/api/v1/users/me", json={"username": "taken.name"})
    assert response.status_code == 409


def test_username_availability(client, user_repository):
    now = datetime.now(UTC)
    user_repository.users["user-2"] = {
        "_id": "user-2",
        "username": "taken.name",
        "created_at": now,
        "updated_at": now,
    }

    taken = client.get("/api/v1/users/username-availability", params={"username": "taken.name"})
    free = client.get("/api/v1/users/username-availability", params={"username": "free.name"})

    assert taken.json()["available"] is False
    assert free.json()["available"] is True
