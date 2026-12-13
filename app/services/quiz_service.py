from datetime import UTC, datetime
from typing import Any

from app.core.exceptions import ForbiddenError, NotFoundError
from app.repositories.quiz_repository import QuizFilter, QuizRepository
from app.schemas.quiz import (
    Quiz,
    QuizCreate,
    QuizPage,
    QuizPreview,
    QuizSort,
    QuizSummary,
    QuizUpdate,
)


class QuizService:
    def __init__(self, repository: QuizRepository, max_quizzes_per_user: int):
        self.repository = repository
        self.max_quizzes_per_user = max_quizzes_per_user

    async def ensure_quota(self, owner_id: str, reserved: int = 0) -> None:
        count = await self.repository.count_by_owner(owner_id)
        if count + reserved >= self.max_quizzes_per_user:
            raise ForbiddenError(
                f"Bạn đã đạt giới hạn {self.max_quizzes_per_user} bộ đề, "
                "hãy xóa bớt trước khi tạo thêm."
            )

    async def create(self, owner_id: str, payload: QuizCreate) -> Quiz:
        await self.ensure_quota(owner_id)

        now = datetime.now(UTC)
        data = payload.model_dump(mode="json")
        data.update(
            owner_id=owner_id,
            question_count=len(payload.questions),
            created_at=now,
            updated_at=now,
        )
        doc = await self.repository.insert(data)
        return Quiz.model_validate(doc)

    async def get(self, quiz_id: str, viewer_id: str) -> Quiz:
        doc = await self._get_visible(quiz_id, viewer_id)
        return Quiz.model_validate(doc)

    async def view(self, quiz_id: str, viewer_id: str) -> Quiz | QuizPreview:
        doc = await self._get_visible(quiz_id, viewer_id)
        if doc["owner_id"] != viewer_id:
            return QuizPreview.model_validate(doc)
        return Quiz.model_validate(doc)

    async def count(self, owner_id: str) -> int:
        return await self.repository.count_by_owner(owner_id)

    async def exists(self, quiz_id: str) -> bool:
        return await self.repository.get(quiz_id) is not None

    async def search(self, f: QuizFilter, sort: QuizSort, page: int, page_size: int) -> QuizPage:
        items, total = await self.repository.find(
            f, sort, skip=(page - 1) * page_size, limit=page_size
        )
        return QuizPage(
            items=[QuizSummary.model_validate(doc) for doc in items],
            total=total,
            page=page,
            page_size=page_size,
        )

    async def update(self, quiz_id: str, owner_id: str, payload: QuizUpdate) -> Quiz:
        await self._get_owned(quiz_id, owner_id)

        data = payload.model_dump(mode="json", exclude_unset=True)
        if payload.questions is not None:
            data["question_count"] = len(payload.questions)
        data["updated_at"] = datetime.now(UTC)

        doc = await self.repository.update(quiz_id, data)
        if doc is None:
            raise NotFoundError("Không tìm thấy bộ đề.")
        return Quiz.model_validate(doc)

    async def delete(self, quiz_id: str, owner_id: str) -> None:
        await self._get_owned(quiz_id, owner_id)
        await self.repository.delete(quiz_id)

    async def _get_visible(self, quiz_id: str, viewer_id: str) -> dict[str, Any]:
        doc = await self.repository.get(quiz_id)
        # Private quizzes of other users are reported as missing
        if doc is None or (doc["owner_id"] != viewer_id and not doc["is_public"]):
            raise NotFoundError("Không tìm thấy bộ đề.")
        return doc

    async def _get_owned(self, quiz_id: str, owner_id: str) -> dict[str, Any]:
        doc = await self._get_visible(quiz_id, owner_id)
        if doc["owner_id"] != owner_id:
            raise ForbiddenError("Bạn chỉ được thay đổi bộ đề của mình.")
        return doc
