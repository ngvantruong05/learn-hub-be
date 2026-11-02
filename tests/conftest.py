from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_user_service
from app.main import app
from app.schemas.user import AuthUser
from app.services.user_service import UserService


class InMemoryUserRepository:
    def __init__(self):
        self.users: dict[str, dict[str, Any]] = {}

    async def get_by_uid(self, uid: str):
        return self.users.get(uid)

    async def get_by_username(self, username: str):
        return next((u for u in self.users.values() if u.get("username") == username), None)

    async def insert(self, data: dict[str, Any]):
        self.users[data["_id"]] = data
        return data

    async def update(self, uid: str, data: dict[str, Any]):
        if uid not in self.users:
            return None
        self.users[uid].update(data)
        return self.users[uid]


@pytest.fixture
def auth_user():
    return AuthUser(uid="user-1", email="user1@example.com", name="User One")


@pytest.fixture
def user_repository():
    return InMemoryUserRepository()


@pytest.fixture
def client(auth_user, user_repository):
    app.dependency_overrides[get_current_user] = lambda: auth_user
    app.dependency_overrides[get_user_service] = lambda: UserService(user_repository)
    yield TestClient(app)
    app.dependency_overrides.clear()
