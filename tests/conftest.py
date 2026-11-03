from typing import Any

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_quiz_service, get_user_service
from app.main import app
from app.repositories.quiz_repository import QuizFilter
from app.schemas.quiz import QuizScope, QuizSort
from app.schemas.user import AuthUser
from app.services.quiz_service import QuizService
from app.services.user_service import UserService

MAX_QUIZZES = 3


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


class InMemoryQuizRepository:
    def __init__(self):
        self.quizzes: dict[str, dict[str, Any]] = {}

    async def get(self, quiz_id: str):
        quiz = self.quizzes.get(quiz_id)
        return dict(quiz) if quiz else None

    async def find(self, f: QuizFilter, sort: QuizSort, skip: int, limit: int):
        def visible(q):
            if f.scope == QuizScope.MINE:
                return q["owner_id"] == f.viewer_id
            if f.scope == QuizScope.PUBLIC:
                return q["is_public"]
            return q["owner_id"] == f.viewer_id or q["is_public"]

        items = [
            q
            for q in self.quizzes.values()
            if visible(q)
            and (not f.search or f.search.lower() in q["title"].lower())
            and (not f.category or f.category in q["categories"])
            and (not f.difficulty or f.difficulty == q["difficulty"])
        ]
        key, reverse = {
            QuizSort.NEWEST: ("created_at", True),
            QuizSort.OLDEST: ("created_at", False),
            QuizSort.TITLE_ASC: ("title", False),
            QuizSort.TITLE_DESC: ("title", True),
        }[sort]
        items.sort(key=lambda q: q[key], reverse=reverse)
        return [dict(q) for q in items[skip : skip + limit]], len(items)

    async def count_by_owner(self, owner_id: str):
        return sum(1 for q in self.quizzes.values() if q["owner_id"] == owner_id)

    async def insert(self, data: dict[str, Any]):
        data["id"] = str(ObjectId())
        self.quizzes[data["id"]] = data
        return dict(data)

    async def update(self, quiz_id: str, data: dict[str, Any]):
        if quiz_id not in self.quizzes:
            return None
        self.quizzes[quiz_id].update(data)
        return dict(self.quizzes[quiz_id])

    async def delete(self, quiz_id: str):
        return self.quizzes.pop(quiz_id, None) is not None


class Session:
    def __init__(self, user: AuthUser):
        self.user = user

    def login_as(self, uid: str):
        self.user = AuthUser(uid=uid, email=f"{uid}@example.com", name=uid)


@pytest.fixture
def max_quizzes():
    return MAX_QUIZZES


@pytest.fixture
def session():
    return Session(AuthUser(uid="user-1", email="user1@example.com", name="User One"))


@pytest.fixture
def user_repository():
    return InMemoryUserRepository()


@pytest.fixture
def quiz_repository():
    return InMemoryQuizRepository()


@pytest.fixture
def client(session, user_repository, quiz_repository):
    app.dependency_overrides[get_current_user] = lambda: session.user
    app.dependency_overrides[get_user_service] = lambda: UserService(user_repository)
    app.dependency_overrides[get_quiz_service] = lambda: QuizService(quiz_repository, MAX_QUIZZES)
    yield TestClient(app)
    app.dependency_overrides.clear()
