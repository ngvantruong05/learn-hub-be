from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import get_settings
from app.core.exceptions import UnauthorizedError
from app.core.security import verify_token
from app.repositories.generation_repository import GenerationRepository
from app.repositories.quiz_repository import QuizRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user import AuthUser
from app.services.ai.gemini import get_quiz_generator
from app.services.generation_service import GenerationLimits, GenerationService
from app.services.quiz_service import QuizService
from app.services.user_service import UserService

bearer_scheme = HTTPBearer(auto_error=False)


def get_db(request: Request) -> AsyncDatabase:
    return request.app.state.db


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> AuthUser:
    if credentials is None:
        raise UnauthorizedError("Missing bearer token")
    return await verify_token(credentials.credentials)


Database = Annotated[AsyncDatabase, Depends(get_db)]
CurrentUser = Annotated[AuthUser, Depends(get_current_user)]


def get_user_service(db: Database) -> UserService:
    return UserService(UserRepository(db))


UserServiceDep = Annotated[UserService, Depends(get_user_service)]


def get_quiz_service(db: Database) -> QuizService:
    settings = get_settings()
    return QuizService(QuizRepository(db), settings.max_quizzes_per_user)


QuizServiceDep = Annotated[QuizService, Depends(get_quiz_service)]


def get_generation_service(
    request: Request, db: Database, quiz_service: QuizServiceDep
) -> GenerationService:
    settings = get_settings()
    limits = GenerationLimits(
        max_per_day=settings.max_generations_per_day,
        max_active=settings.max_active_generations_per_user,
        chars_per_question=settings.chars_per_question,
        min_source_chars=settings.min_source_chars,
    )
    return GenerationService(
        GenerationRepository(db),
        quiz_service,
        get_quiz_generator(),
        request.app.state.generation_semaphore,
        limits,
    )


GenerationServiceDep = Annotated[GenerationService, Depends(get_generation_service)]
