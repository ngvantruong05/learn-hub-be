import asyncio
from typing import Any

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from app.api.deps import (
    get_current_user,
    get_generation_service,
    get_quiz_service,
    get_user_service,
)
from app.main import app
from app.repositories.generation_repository import ACTIVE_STATUSES
from app.repositories.quiz_repository import QuizFilter
from app.schemas.generation import (
    GeneratedQuestion,
    GeneratedQuiz,
    GenerationOptions,
    GenerationStatus,
    TokenUsage,
)
from app.schemas.quiz import QuestionType, QuizScope, QuizSort
from app.schemas.user import AuthUser
from app.services.ai.gemini import GenerationResult
from app.services.documents.content import SourceContent
from app.services.generation_service import GenerationLimits, GenerationService
from app.services.quiz_service import QuizService
from app.services.user_service import UserService

MAX_QUIZZES = 3
LIMITS = GenerationLimits(
    max_per_day=5, max_active=2, chars_per_question=2500, min_source_chars=10_000
)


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


class InMemoryGenerationRepository:
    def __init__(self):
        self.generations: dict[str, dict[str, Any]] = {}

    async def insert(self, data: dict[str, Any]):
        data["id"] = str(ObjectId())
        self.generations[data["id"]] = data
        return dict(data)

    async def get(self, generation_id: str, owner_id: str):
        doc = self.generations.get(generation_id)
        return dict(doc) if doc and doc["owner_id"] == owner_id else None

    async def list_recent(self, owner_id: str, limit: int):
        docs = [dict(d) for d in self.generations.values() if d["owner_id"] == owner_id]
        return sorted(docs, key=lambda d: d["created_at"], reverse=True)[:limit]

    async def count_active(self, owner_id: str):
        return sum(
            1
            for d in self.generations.values()
            if d["owner_id"] == owner_id and d["status"] in ACTIVE_STATUSES
        )

    async def count_billable_since(self, owner_id: str, since):
        return sum(
            1
            for d in self.generations.values()
            if d["owner_id"] == owner_id
            and d["created_at"] >= since
            and (d["status"] != "failed" or d.get("usage") is not None)
        )

    async def find_reusable(self, owner_id: str, source_key: str, since):
        matches = [
            d
            for d in self.generations.values()
            if d["owner_id"] == owner_id
            and d["source_key"] == source_key
            and d["created_at"] >= since
            and d["status"] != "failed"
        ]
        return dict(max(matches, key=lambda d: d["created_at"])) if matches else None

    async def set_status(self, generation_id: str, status: GenerationStatus, **fields):
        await self.set_fields(generation_id, status=status.value, **fields)

    async def set_fields(self, generation_id: str, **fields):
        self.generations[generation_id].update(fields)


def fake_question(index: int, question_type: QuestionType) -> GeneratedQuestion:
    base = {
        "type": question_type,
        "question": f"Question {index}?",
        "explanation": "Because.",
        "source_excerpt": "Quoted text",
        "source_page": 1,
    }
    match question_type:
        case QuestionType.MULTIPLE_CHOICE:
            base.update(options=["A", "B", "C", "D"], correct_option=index % 4)
        case QuestionType.TRUE_FALSE:
            base["is_true"] = index % 2 == 0
        case QuestionType.FILL_BLANK:
            base.update(question=f"Blank ___ number {index}", answers=["one", "One", " "])
        case QuestionType.SHORT_ANSWER:
            base["answers"] = ["A sample answer"]
    return GeneratedQuestion(**base)


class FakeQuizGenerator:
    def __init__(self):
        self.calls: list[tuple[SourceContent, GenerationOptions]] = []
        self.error: Exception | None = None

    async def generate_quiz(self, source: SourceContent, options: GenerationOptions):
        self.calls.append((source, options))
        if self.error:
            raise self.error

        types = options.question_types
        questions = [fake_question(i, types[i % len(types)]) for i in range(options.question_count)]
        # Items the mapper must drop: broken, duplicated and of a type not requested
        questions.append(
            GeneratedQuestion(
                type=QuestionType.MULTIPLE_CHOICE,
                question="Broken?",
                options=["A"],
                correct_option=3,
                explanation="",
                source_excerpt="",
            )
        )
        questions.append(questions[0].model_copy())
        questions.append(
            GeneratedQuestion(
                type=QuestionType.FILL_BLANK,
                question="Missing blank marker",
                answers=["x"],
                explanation="",
                source_excerpt="",
            )
        )
        quiz = GeneratedQuiz(
            title="Generated quiz",
            description="Made by the fake generator.",
            categories=["physics", "physics"],
            questions=questions,
        )
        return GenerationResult(quiz, TokenUsage(model="fake", prompt_tokens=10, total_tokens=30))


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
def generation_repository():
    return InMemoryGenerationRepository()


@pytest.fixture
def quiz_generator():
    return FakeQuizGenerator()


@pytest.fixture
def client(session, user_repository, quiz_repository, generation_repository, quiz_generator):
    def quiz_service():
        return QuizService(quiz_repository, MAX_QUIZZES)

    app.dependency_overrides[get_current_user] = lambda: session.user
    app.dependency_overrides[get_user_service] = lambda: UserService(user_repository)
    app.dependency_overrides[get_quiz_service] = quiz_service
    app.dependency_overrides[get_generation_service] = lambda: GenerationService(
        generation_repository, quiz_service(), quiz_generator, asyncio.Semaphore(1), LIMITS
    )
    yield TestClient(app)
    app.dependency_overrides.clear()
