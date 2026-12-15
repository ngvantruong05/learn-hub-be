from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import get_settings
from app.core.exceptions import UnauthorizedError
from app.core.security import verify_token
from app.repositories.attempt_repository import AttemptRepository
from app.repositories.generation_repository import GenerationRepository
from app.repositories.material_chat_repository import MaterialChatRepository
from app.repositories.material_repository import MaterialRepository
from app.repositories.quiz_repository import QuizRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user import AuthUser
from app.services.ai.gemini import get_material_chat_responder, get_quiz_generator
from app.services.attempt_service import AttemptService
from app.services.documents.cache import get_source_cache
from app.services.generation_service import GenerationLimits, GenerationService
from app.services.material_chat_service import MaterialChatLimits, MaterialChatService
from app.services.material_service import MaterialLimits, MaterialService
from app.services.quiz_service import QuizService
from app.services.storage.s3_storage import get_file_storage
from app.services.user_service import UserService

bearer_scheme = HTTPBearer(auto_error=False)


def get_db(request: Request) -> AsyncDatabase:
    return request.app.state.db


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> AuthUser:
    if credentials is None:
        raise UnauthorizedError("Bạn cần đăng nhập để tiếp tục.")
    return await verify_token(credentials.credentials)


Database = Annotated[AsyncDatabase, Depends(get_db)]
CurrentUser = Annotated[AuthUser, Depends(get_current_user)]


def get_user_service(db: Database) -> UserService:
    return UserService(UserRepository(db), get_file_storage())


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


def get_attempt_service(db: Database, quiz_service: QuizServiceDep) -> AttemptService:
    return AttemptService(AttemptRepository(db), quiz_service)


AttemptServiceDep = Annotated[AttemptService, Depends(get_attempt_service)]


def get_material_service(db: Database) -> MaterialService:
    settings = get_settings()
    limits = MaterialLimits(
        max_storage_bytes=settings.max_storage_mb_per_user * 1024 * 1024,
        download_link_seconds=settings.download_link_seconds,
        max_pages=settings.max_document_pages,
    )
    return MaterialService(
        MaterialRepository(db),
        get_file_storage(),
        limits,
        get_source_cache(),
        MaterialChatRepository(db),
    )


MaterialServiceDep = Annotated[MaterialService, Depends(get_material_service)]


def get_material_chat_service(
    db: Database, material_service: MaterialServiceDep
) -> MaterialChatService:
    settings = get_settings()
    limits = MaterialChatLimits(
        max_per_day=settings.max_chat_messages_per_day,
        max_context_chars=settings.max_chat_context_chars,
    )
    return MaterialChatService(
        MaterialChatRepository(db),
        material_service,
        get_material_chat_responder(),
        limits,
    )


MaterialChatServiceDep = Annotated[MaterialChatService, Depends(get_material_chat_service)]
