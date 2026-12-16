import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.core.exceptions import AppError, NotFoundError, TooManyRequestsError
from app.repositories.generation_repository import GenerationRepository
from app.schemas.generation import (
    GeneratedQuiz,
    Generation,
    GenerationOptions,
    GenerationStatus,
    SourceType,
    TokenUsage,
)
from app.services.ai.gemini import QuizGenerator
from app.services.ai.quiz_mapper import collect_questions, to_quiz
from app.services.documents.content import MAX_TEXT_CHARS, SourceContent
from app.services.quiz_service import QuizService

SourceLoader = Callable[[], Awaitable[SourceContent]]

logger = logging.getLogger(__name__)

DAY = timedelta(days=1)
# Extra AI calls for the questions still missing when some came back broken or repeated
MAX_TOP_UPS = 2


@dataclass
class GenerationLimits:
    max_per_day: int
    max_active: int
    chars_per_question: int
    min_source_chars: int

    def source_budget(self, question_count: int) -> int:
        budget = max(self.min_source_chars, question_count * self.chars_per_question)
        return min(budget, MAX_TEXT_CHARS)


def make_source_key(kind: str, payload: bytes, options: GenerationOptions) -> str:
    digest = hashlib.sha256(kind.encode())
    digest.update(payload)
    digest.update(options.model_dump_json().encode())
    return digest.hexdigest()


class GenerationService:
    def __init__(
        self,
        repository: GenerationRepository,
        quiz_service: QuizService,
        generator: QuizGenerator,
        semaphore: asyncio.Semaphore,
        limits: GenerationLimits,
    ):
        self.repository = repository
        self.quiz_service = quiz_service
        self.generator = generator
        self.semaphore = semaphore
        self.limits = limits

    async def start(
        self,
        owner_id: str,
        source_type: SourceType,
        source_name: str | None,
        source_key: str,
        options: GenerationOptions,
        force_new: bool = False,
    ) -> tuple[Generation, bool]:
        """Returns the generation and whether a new job has to run."""
        since = datetime.now(UTC) - DAY

        # Same material and options sent again (double tap, retry): reuse instead of
        # paying for another AI call
        if not force_new:
            existing = await self._find_reusable(owner_id, source_key, since)
            if existing is not None:
                return existing, False

        active = await self.repository.count_active(owner_id)
        if active >= self.limits.max_active:
            raise TooManyRequestsError("Hãy chờ các bộ đề đang tạo hoàn tất.")
        if await self.repository.count_billable_since(owner_id, since) >= self.limits.max_per_day:
            raise TooManyRequestsError(
                f"Bạn đã dùng hết {self.limits.max_per_day} lượt tạo đề bằng AI hôm nay, "
                "hãy thử lại vào ngày mai."
            )
        await self.quiz_service.ensure_quota(owner_id, reserved=active)

        now = datetime.now(UTC)
        doc = await self.repository.insert(
            {
                "owner_id": owner_id,
                "status": GenerationStatus.PENDING.value,
                "source_type": source_type.value,
                "source_name": source_name,
                "source_key": source_key,
                "options": options.model_dump(mode="json"),
                "quiz_id": None,
                "error": None,
                "created_at": now,
                "updated_at": now,
            }
        )
        return Generation.model_validate(doc), True

    async def run(
        self,
        generation_id: str,
        owner_id: str,
        options: GenerationOptions,
        load_source: SourceLoader,
    ) -> None:
        async with self.semaphore:
            await self.repository.set_status(generation_id, GenerationStatus.PROCESSING)
            try:
                source = await load_source()
                source.limit_to(self.limits.source_budget(options.question_count))
                await self.repository.set_fields(
                    generation_id, extraction=source.extraction.model_dump()
                )
                # The app shows the quiz as being saved once the usage is stored, so it is
                # only stored after the last AI call
                replies, usage = await self._ask_ai(generation_id, source, options)
                await self.repository.set_fields(generation_id, usage=usage.model_dump())
                quiz = await self.quiz_service.create(owner_id, to_quiz(replies, options))
            except AppError as e:
                await self.repository.set_status(
                    generation_id, GenerationStatus.FAILED, error=e.message
                )
            except Exception:
                logger.exception("Quiz generation %s failed", generation_id)
                await self.repository.set_status(
                    generation_id,
                    GenerationStatus.FAILED,
                    error="Đã có lỗi xảy ra khi tạo đề, vui lòng thử lại.",
                )
            else:
                await self.repository.set_status(
                    generation_id, GenerationStatus.COMPLETED, quiz_id=quiz.id
                )

    async def _ask_ai(
        self, generation_id: str, source: SourceContent, options: GenerationOptions
    ) -> tuple[list[GeneratedQuiz], TokenUsage]:
        """Asks the AI for the quiz, then again for the questions still missing."""
        result = await self.generator.generate_quiz(source, options)
        replies, usage = [result.quiz], result.usage

        for _ in range(MAX_TOP_UPS):
            questions = collect_questions(replies, options)
            missing = options.question_count - len(questions)
            if missing <= 0:
                break
            try:
                result = await self.generator.generate_quiz(
                    source,
                    options.model_copy(update={"question_count": missing}),
                    existing=[q.question for q in questions],
                )
            except AppError as e:
                if not questions:
                    # The first call was paid for, so the job still counts in the daily limit
                    await self.repository.set_fields(generation_id, usage=usage.model_dump())
                    raise
                # The questions already made are still worth a quiz
                logger.warning("Asking for %d missing questions failed: %s", missing, e.message)
                break
            replies.append(result.quiz)
            usage = _combined(usage, result.usage)
            if len(collect_questions(replies, options)) == len(questions):
                # Nothing new came back, the material has nothing more to ask about
                break
        return replies, usage

    async def used_today(self, owner_id: str) -> int:
        return await self.repository.count_billable_since(owner_id, datetime.now(UTC) - DAY)

    async def get(self, generation_id: str, owner_id: str) -> Generation:
        doc = await self.repository.get(generation_id, owner_id)
        if doc is None:
            raise NotFoundError("Không tìm thấy yêu cầu tạo đề.")
        return Generation.model_validate(doc)

    async def list_recent(self, owner_id: str, limit: int = 10) -> list[Generation]:
        docs = await self.repository.list_recent(owner_id, limit)
        return [Generation.model_validate(doc) for doc in docs]

    async def _find_reusable(
        self, owner_id: str, source_key: str, since: datetime
    ) -> Generation | None:
        doc = await self.repository.find_reusable(owner_id, source_key, since)
        if doc is None:
            return None
        # The quiz may have been deleted since, then a new one is needed
        if doc.get("quiz_id") and not await self.quiz_service.exists(doc["quiz_id"]):
            return None
        return Generation.model_validate(doc)


def _combined(first: TokenUsage, more: TokenUsage) -> TokenUsage:
    return TokenUsage(
        model=first.model,
        prompt_tokens=first.prompt_tokens + more.prompt_tokens,
        output_tokens=first.output_tokens + more.output_tokens,
        total_tokens=first.total_tokens + more.total_tokens,
    )
