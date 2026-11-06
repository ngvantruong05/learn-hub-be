from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.deps import AttemptServiceDep, CurrentUser
from app.schemas.attempt import (
    AnswerSubmit,
    Attempt,
    AttemptCreate,
    AttemptPage,
    AttemptQuestion,
    AttemptStats,
    AttemptStatus,
    SelfCheck,
)

router = APIRouter(prefix="/attempts", tags=["attempts"])


@router.post("", response_model=Attempt, status_code=status.HTTP_201_CREATED)
async def start_attempt(
    payload: AttemptCreate,
    response: Response,
    current_user: CurrentUser,
    service: AttemptServiceDep,
):
    """Starts a quiz, or returns the unfinished attempt on it (status 200)."""
    attempt, created = await service.start(current_user.uid, payload)
    if not created:
        response.status_code = status.HTTP_200_OK
    return attempt


@router.get("", response_model=AttemptPage)
async def list_attempts(
    current_user: CurrentUser,
    service: AttemptServiceDep,
    quiz_id: str | None = None,
    attempt_status: Annotated[AttemptStatus | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    return await service.search(current_user.uid, quiz_id, attempt_status, page, page_size)


@router.get("/stats", response_model=AttemptStats)
async def get_stats(current_user: CurrentUser, service: AttemptServiceDep):
    return await service.stats(current_user.uid)


@router.get("/{attempt_id}", response_model=Attempt)
async def get_attempt(attempt_id: str, current_user: CurrentUser, service: AttemptServiceDep):
    return await service.get(attempt_id, current_user.uid)


@router.put("/{attempt_id}/answers/{index}", response_model=AttemptQuestion)
async def answer_question(
    attempt_id: str,
    index: int,
    payload: AnswerSubmit,
    current_user: CurrentUser,
    service: AttemptServiceDep,
):
    return await service.answer(attempt_id, current_user.uid, index, payload.value)


@router.post("/{attempt_id}/answers/{index}/self-check", response_model=AttemptQuestion)
async def self_check_answer(
    attempt_id: str,
    index: int,
    payload: SelfCheck,
    current_user: CurrentUser,
    service: AttemptServiceDep,
):
    """Lets the learner mark a short answer after comparing it with the sample answers."""
    return await service.self_check(attempt_id, current_user.uid, index, payload.correct)


@router.post("/{attempt_id}/submit", response_model=Attempt)
async def submit_attempt(attempt_id: str, current_user: CurrentUser, service: AttemptServiceDep):
    return await service.submit(attempt_id, current_user.uid)


@router.delete("/{attempt_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_attempt(attempt_id: str, current_user: CurrentUser, service: AttemptServiceDep):
    await service.delete(attempt_id, current_user.uid)
