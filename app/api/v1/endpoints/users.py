from typing import Annotated

from fastapi import APIRouter, Query, Request, Response, UploadFile

from app.api.deps import (
    CurrentUser,
    GenerationServiceDep,
    MaterialServiceDep,
    QuizServiceDep,
    UserServiceDep,
)
from app.api.uploads import read_upload, upload_body_limit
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


@router.put(
    "/me/avatar",
    response_model=User,
    max_body_size=upload_body_limit(get_settings().max_avatar_mb),
)
async def upload_avatar(
    file: UploadFile, request: Request, current_user: CurrentUser, service: UserServiceDep
):
    data = await read_upload(file, get_settings().max_avatar_mb)
    await service.get_or_create(current_user)
    url_path = request.app.url_path_for("get_avatar", uid=current_user.uid)
    return await service.set_avatar(current_user.uid, data, str(url_path))


@router.delete("/me/avatar", response_model=User)
async def delete_avatar(current_user: CurrentUser, service: UserServiceDep):
    await service.get_or_create(current_user)
    return await service.remove_avatar(current_user.uid)


@router.get("/{uid}/avatar", name="get_avatar")
async def get_avatar(uid: str, service: UserServiceDep):
    """Public, so apps can show the picture like any image link, without a token."""
    data, content_type = await service.get_avatar(uid)
    return Response(
        content=data,
        media_type=content_type,
        headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )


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
