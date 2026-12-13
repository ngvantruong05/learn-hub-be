from datetime import UTC, datetime, timedelta
from typing import Any

from pymongo.errors import DuplicateKeyError

from app.core.exceptions import ConflictError, NotFoundError, ValidationAppError
from app.repositories.attempt_repository import AttemptRepository
from app.schemas.attempt import (
    Attempt,
    AttemptCreate,
    AttemptMode,
    AttemptPage,
    AttemptQuestion,
    AttemptStats,
    AttemptStatus,
    AttemptSummary,
)
from app.schemas.quiz import QuestionType
from app.services.grading import calculate_score, grade
from app.services.quiz_service import QuizService

REVEALED_FIELDS = (
    "answer",
    "accepted_answers",
    "sample_answers",
    "explanation",
    "source_excerpt",
    "source_page",
)


class AttemptService:
    def __init__(self, repository: AttemptRepository, quiz_service: QuizService):
        self.repository = repository
        self.quiz_service = quiz_service

    async def start(self, owner_id: str, payload: AttemptCreate) -> tuple[Attempt, bool]:
        """Returns the attempt and whether it was newly created."""
        await self._finish_overdue(owner_id)

        existing = await self._resume(owner_id, payload)
        if existing is not None:
            return existing, False

        quiz = (await self.quiz_service.get(payload.quiz_id, owner_id)).model_dump(mode="json")
        now = datetime.now(UTC)
        minutes = payload.time_limit_minutes
        data = {
            "owner_id": owner_id,
            "quiz_id": payload.quiz_id,
            "quiz_title": quiz["title"],
            "mode": payload.mode.value,
            "status": AttemptStatus.IN_PROGRESS.value,
            # A copy of the questions, so editing or deleting the quiz keeps the history intact
            "questions": quiz["questions"],
            "question_count": len(quiz["questions"]),
            "responses": [None] * len(quiz["questions"]),
            "time_limit_minutes": minutes,
            "expires_at": now + timedelta(minutes=minutes) if minutes else None,
            "started_at": now,
            "submitted_at": None,
        }
        try:
            doc = await self.repository.insert(data)
        except DuplicateKeyError:
            # Two start requests raced, the unique index let only one through
            existing = await self._resume(owner_id, payload)
            if existing is None:
                raise
            return existing, False
        return to_attempt(doc), True

    async def get(self, attempt_id: str, owner_id: str) -> Attempt:
        return to_attempt(await self._load(attempt_id, owner_id))

    async def search(
        self,
        owner_id: str,
        quiz_id: str | None,
        status: AttemptStatus | None,
        page: int,
        page_size: int,
    ) -> AttemptPage:
        await self._finish_overdue(owner_id)
        items, total = await self.repository.find(
            owner_id, quiz_id, status, skip=(page - 1) * page_size, limit=page_size
        )
        return AttemptPage(
            items=[to_summary(doc) for doc in items],
            total=total,
            page=page,
            page_size=page_size,
        )

    async def answer(
        self, attempt_id: str, owner_id: str, index: int, value: bool | int | str
    ) -> AttemptQuestion:
        doc = await self._load(attempt_id, owner_id)
        if doc["status"] != AttemptStatus.IN_PROGRESS:
            raise ConflictError("Lượt làm bài này đã kết thúc.")

        question = _question_at(doc, index)
        is_practice = doc["mode"] == AttemptMode.PRACTICE
        response = {
            "value": value,
            "is_correct": grade(question, value),
            "self_correct": None,
            "answered_at": datetime.now(UTC),
        }
        # Practice shows the answer right away, so changing it afterwards would be cheating.
        # Exam answers stay editable until the attempt is submitted.
        updated = await self.repository.save_response(
            attempt_id, owner_id, index, response, only_if_unanswered=is_practice
        )
        if updated is None:
            raise ConflictError("Câu hỏi này đã được trả lời.")
        return to_question(updated, index)

    async def self_check(
        self, attempt_id: str, owner_id: str, index: int, correct: bool
    ) -> AttemptQuestion:
        doc = await self._load(attempt_id, owner_id)
        question = _question_at(doc, index)
        if question["type"] != QuestionType.SHORT_ANSWER:
            raise ValidationAppError("Chỉ câu tự luận ngắn mới tự đánh giá được.")
        if not _is_revealed(doc, index):
            raise ConflictError("Đáp án mẫu chưa được mở.")
        if doc["responses"][index] is None:
            raise ConflictError("Hãy trả lời câu hỏi trước.")

        updated = await self.repository.save_self_check(attempt_id, owner_id, index, correct)
        return to_question(updated, index)

    async def submit(self, attempt_id: str, owner_id: str) -> Attempt:
        doc = await self._load(attempt_id, owner_id)
        if doc["status"] == AttemptStatus.SUBMITTED:
            return to_attempt(doc)
        return to_attempt(await self._finish(doc, owner_id))

    async def delete(self, attempt_id: str, owner_id: str) -> None:
        if not await self.repository.delete(attempt_id, owner_id):
            raise NotFoundError("Không tìm thấy lượt làm bài.")

    async def stats(self, owner_id: str) -> AttemptStats:
        await self._finish_overdue(owner_id)
        data = await self.repository.stats(owner_id)
        if data["average_score"] is not None:
            data["average_score"] = round(data["average_score"], 1)
        return AttemptStats(**data)

    async def _resume(self, owner_id: str, payload: AttemptCreate) -> Attempt | None:
        doc = await self.repository.get_in_progress(owner_id, payload.quiz_id)
        if doc is None:
            return None
        if doc["mode"] != payload.mode:
            raise ConflictError("Hãy hoàn thành hoặc xóa bài làm dở của bộ đề này trước.")
        return to_attempt(doc)

    async def _load(self, attempt_id: str, owner_id: str) -> dict[str, Any]:
        doc = await self.repository.get(attempt_id, owner_id)
        if doc is None:
            raise NotFoundError("Không tìm thấy lượt làm bài.")
        if doc["status"] == AttemptStatus.IN_PROGRESS and _is_overdue(doc):
            return await self._finish(doc, owner_id)
        return doc

    async def _finish(self, doc: dict[str, Any], owner_id: str) -> dict[str, Any]:
        result = calculate_score(doc["questions"], doc["responses"])
        result["submitted_at"] = datetime.now(UTC)
        finished = await self.repository.finish(doc["id"], owner_id, result)
        # None means another request submitted it first
        return finished or await self.repository.get(doc["id"], owner_id)

    async def _finish_overdue(self, owner_id: str) -> None:
        for doc in await self.repository.find_expired(owner_id, datetime.now(UTC)):
            await self._finish(doc, owner_id)


def _is_overdue(doc: dict[str, Any]) -> bool:
    return doc["expires_at"] is not None and doc["expires_at"] <= datetime.now(UTC)


def _question_at(doc: dict[str, Any], index: int) -> dict[str, Any]:
    if not 0 <= index < len(doc["questions"]):
        raise NotFoundError("Không tìm thấy câu hỏi.")
    return doc["questions"][index]


def _is_revealed(doc: dict[str, Any], index: int) -> bool:
    if doc["status"] == AttemptStatus.SUBMITTED:
        return True
    return doc["mode"] == AttemptMode.PRACTICE and doc["responses"][index] is not None


def to_question(doc: dict[str, Any], index: int) -> AttemptQuestion:
    question = doc["questions"][index]
    response = doc["responses"][index]
    revealed = _is_revealed(doc, index)

    if response is not None and not revealed:
        response = {**response, "is_correct": None}
    extra = {field: question.get(field) for field in REVEALED_FIELDS} if revealed else {}
    return AttemptQuestion(
        index=index,
        type=question["type"],
        question=question["question"],
        options=question.get("options"),
        response=response,
        **extra,
    )


def to_summary(doc: dict[str, Any]) -> AttemptSummary:
    answered = sum(1 for response in doc["responses"] if response is not None)
    return AttemptSummary.model_validate({**doc, "answered_count": answered})


def to_attempt(doc: dict[str, Any]) -> Attempt:
    questions = [to_question(doc, i) for i in range(len(doc["questions"]))]
    summary = to_summary(doc)
    return Attempt(**summary.model_dump(), questions=questions)
