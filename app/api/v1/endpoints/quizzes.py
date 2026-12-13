from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, QuizServiceDep
from app.repositories.quiz_repository import QuizFilter
from app.schemas.quiz import (
    Category,
    Difficulty,
    Quiz,
    QuizCreate,
    QuizPage,
    QuizPreview,
    QuizScope,
    QuizSort,
    QuizUpdate,
)

router = APIRouter(prefix="/quizzes", tags=["quizzes"])


@router.get("", response_model=QuizPage)
async def search_quizzes(
    current_user: CurrentUser,
    service: QuizServiceDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    scope: QuizScope = QuizScope.ALL,
    category: Category | None = None,
    difficulty: Difficulty | None = None,
    sort: QuizSort = QuizSort.NEWEST,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    f = QuizFilter(
        viewer_id=current_user.uid,
        scope=scope,
        search=q,
        category=category,
        difficulty=difficulty,
    )
    return await service.search(f, sort, page, page_size)


@router.post("", response_model=Quiz, status_code=status.HTTP_201_CREATED)
async def create_quiz(payload: QuizCreate, current_user: CurrentUser, service: QuizServiceDep):
    return await service.create(current_user.uid, payload)


@router.get("/{quiz_id}", response_model=Quiz | QuizPreview)
async def get_quiz(quiz_id: str, current_user: CurrentUser, service: QuizServiceDep):
    return await service.view(quiz_id, current_user.uid)


@router.patch("/{quiz_id}", response_model=Quiz)
async def update_quiz(
    quiz_id: str, payload: QuizUpdate, current_user: CurrentUser, service: QuizServiceDep
):
    return await service.update(quiz_id, current_user.uid, payload)


@router.delete("/{quiz_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_quiz(quiz_id: str, current_user: CurrentUser, service: QuizServiceDep):
    await service.delete(quiz_id, current_user.uid)
