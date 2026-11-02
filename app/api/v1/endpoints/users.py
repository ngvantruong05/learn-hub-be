from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, UserServiceDep
from app.schemas.user import USERNAME_PATTERN, User, UsernameAvailability, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=User)
async def get_me(current_user: CurrentUser, service: UserServiceDep):
    return await service.get_or_create(current_user)


@router.patch("/me", response_model=User)
async def update_me(payload: UserUpdate, current_user: CurrentUser, service: UserServiceDep):
    await service.get_or_create(current_user)
    return await service.update_profile(current_user.uid, payload)


@router.get("/username-availability", response_model=UsernameAvailability)
async def check_username(
    username: Annotated[str, Query(pattern=USERNAME_PATTERN)],
    current_user: CurrentUser,
    service: UserServiceDep,
):
    available = await service.is_username_available(username, current_user.uid)
    return UsernameAvailability(username=username, available=available)
