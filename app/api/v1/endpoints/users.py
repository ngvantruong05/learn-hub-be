from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import (
    CurrentUser,
    GenerationServiceDep,
    MaterialServiceDep,
    QuizServiceDep,
    UserServiceDep,
)
from app.core.config import get_settings
from app.schemas.user import (
    USERNAME_PATTERN,
    Usage,
    UsageItem,
    User,
    UsernameAvailability,
    UserUpdate,
)

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=User)
async def get_me(current_user: CurrentUser, service: UserServiceDep):
    return await service.get_or_create(current_user)


@router.patch("/me", response_model=User)
async def update_me(payload: UserUpdate, current_user: CurrentUser, service: UserServiceDep):
    await service.get_or_create(current_user)
    return await service.update_profile(current_user.uid, payload)


@router.get("/me/usage", response_model=Usage)
async def get_usage(
    current_user: CurrentUser,
    quizzes: QuizServiceDep,
    materials: MaterialServiceDep,
    generations: GenerationServiceDep,
):
    settings = get_settings()
    uid = current_user.uid
    return Usage(
        quizzes=UsageItem(used=await quizzes.count(uid), limit=settings.max_quizzes_per_user),
        storage_bytes=UsageItem(
            used=await materials.storage_used(uid),
            limit=settings.max_storage_mb_per_user * 1024 * 1024,
        ),
        ai_generations_today=UsageItem(
            used=await generations.used_today(uid), limit=settings.max_generations_per_day
        ),
    )


@router.get("/username-availability", response_model=UsernameAvailability)
async def check_username(
    username: Annotated[str, Query(pattern=USERNAME_PATTERN)],
    current_user: CurrentUser,
    service: UserServiceDep,
):
    available = await service.is_username_available(username, current_user.uid)
    return UsernameAvailability(username=username, available=available)
