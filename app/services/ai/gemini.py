import asyncio
import io
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol, TypeVar

import httpx
from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.schemas.generation import GeneratedQuiz, GenerationOptions, TokenUsage
from app.schemas.material_chat import GeneratedChatReply
from app.services.ai.prompts import (
    CHAT_SYSTEM_PROMPT,
    QUIZ_SYSTEM_PROMPT,
    build_chat_prompt,
    build_quiz_prompt,
)
from app.services.documents.content import SourceContent

logger = logging.getLogger(__name__)

# Overloaded or temporarily failing model, worth trying the next one
RETRYABLE_STATUS_CODES = {429, 500, 503, 504}
# Extra attempts on the same model when the JSON comes back broken
INVALID_RESPONSE_RETRIES = 1
# Bigger files, like long scanned PDFs, go through the Files API once instead of being
# resent inline with every retry and fallback model
MAX_INLINE_BYTES = 20 * 1024 * 1024
FILE_READY_CHECKS = 30
FILE_READY_CHECK_SECONDS = 2
# Gemini deletes uploaded files after 48 hours, a kept file is only reused well before that
KEEP_FILE_SECONDS = 46 * 60 * 60
MAX_KEPT_FILES = 100

T = TypeVar("T", bound=BaseModel)


class AIError(AppError):
    status_code = 502


@dataclass
class GenerationResult:
    quiz: GeneratedQuiz
    usage: TokenUsage


@dataclass
class ChatGenerationResult:
    reply: GeneratedChatReply
    usage: TokenUsage


class QuizGenerator(Protocol):
    async def generate_quiz(
        self, source: SourceContent, options: GenerationOptions, existing: list[str] | None = None
    ) -> GenerationResult: ...


class MaterialChatResponder(Protocol):
    async def answer_question(
        self,
        source: SourceContent,
        filename: str,
        question: str,
        history: list[tuple[str, str]],
    ) -> ChatGenerationResult: ...


class _GeminiRunner:
    # Leave big files of stored materials on Gemini, so later calls about the same
    # material skip uploading them again
    keep_files = False

    def __init__(self, api_key: str, models: list[str], timeout_seconds: int, thinking_level: str):
        # The SDK retries 5 times with up to 60s backoff by default, which can stall a job
        # for minutes. Keep it short and let the fallback models take over instead.
        http_options = types.HttpOptions(
            timeout=timeout_seconds * 1000,
            retry_options=types.HttpRetryOptions(attempts=2, max_delay=5),
        )
        self.client = genai.Client(api_key=api_key, http_options=http_options)
        self.models = models
        # Thinking tokens are billed as output; LOW removed them without hurting quality
        self.thinking = types.ThinkingConfig(thinking_level=thinking_level)
        self._kept_files: dict[str, tuple[types.File, float]] = {}

    async def generate_structured(
        self,
        *,
        contents: list[types.Part | str],
        system_instruction: str,
        response_schema: type[T],
        temperature: float,
    ) -> tuple[T, TokenUsage]:
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=response_schema,
            temperature=temperature,
            thinking_config=self.thinking,
        )

        quota_hit = invalid_response = False
        for model in self.models:
            for _ in range(1 + INVALID_RESPONSE_RETRIES):
                try:
                    response = await self.client.aio.models.generate_content(
                        model=model, contents=contents, config=config
                    )
                except errors.APIError as e:
                    logger.warning("Gemini model %s failed: %s %s", model, e.code, e.status)
                    if e.code not in RETRYABLE_STATUS_CODES:
                        raise AIError("AI không xử lý được tài liệu này.") from e
                    quota_hit = quota_hit or e.code == 429
                    break
                except httpx.TransportError as e:
                    logger.warning("Gemini model %s unreachable: %r", model, e)
                    raise _network_error(e) from e

                if isinstance(response.parsed, response_schema):
                    return response.parsed, _usage(model, response)
                logger.warning("Gemini model %s returned invalid JSON", model)
                invalid_response = True

        if invalid_response:
            raise AIError("AI trả về kết quả không hợp lệ, vui lòng thử lại.")
        if quota_hit:
            raise AIError("Lượt dùng AI miễn phí tạm thời đã hết, vui lòng thử lại sau.")
        raise AIError("Dịch vụ AI đang bận, vui lòng thử lại sau.")

    @asynccontextmanager
    async def source_part(self, source: SourceContent) -> AsyncIterator[types.Part]:
        if source.data is None:
            yield types.Part.from_text(text=source.text or "")
        elif len(source.data) <= MAX_INLINE_BYTES:
            yield types.Part.from_bytes(data=source.data, mime_type=source.mime_type)
        else:
            key = source.cache_key if self.keep_files else None
            file = self._kept_file(key) if key else None
            uploaded = file is None
            if uploaded:
                file = await self._upload(source.data, source.mime_type)
            try:
                yield types.Part.from_uri(file_uri=file.uri, mime_type=source.mime_type)
            except BaseException:
                # The kept file may be why the call failed, so it is not used again
                if not uploaded:
                    self._kept_files.pop(key, None)
                await self._delete(file.name)
                raise
            if key is None:
                await self._delete(file.name)
            elif uploaded:
                self._keep_file(key, file)

    def _kept_file(self, key: str) -> types.File | None:
        entry = self._kept_files.get(key)
        if entry is None:
            return None
        file, uploaded_at = entry
        if time.monotonic() - uploaded_at >= KEEP_FILE_SECONDS:
            del self._kept_files[key]
            return None
        return file

    def _keep_file(self, key: str, file: types.File) -> None:
        self._kept_files.pop(key, None)
        self._kept_files[key] = (file, time.monotonic())
        if len(self._kept_files) > MAX_KEPT_FILES:
            # Gemini deletes the forgotten file itself once it expires
            del self._kept_files[next(iter(self._kept_files))]

    async def _upload(self, data: bytes, mime_type: str) -> types.File:
        try:
            file = await self.client.aio.files.upload(
                file=io.BytesIO(data), config=types.UploadFileConfig(mime_type=mime_type)
            )
            for _ in range(FILE_READY_CHECKS):
                if file.state != types.FileState.PROCESSING:
                    break
                await asyncio.sleep(FILE_READY_CHECK_SECONDS)
                file = await self.client.aio.files.get(name=file.name)
        except errors.APIError as e:
            logger.warning("Gemini file upload failed: %s %s", e.code, e.status)
            raise AIError("AI chưa đọc được tệp này, vui lòng thử lại sau.") from e
        except httpx.TransportError as e:
            logger.warning("Gemini file upload failed: %r", e)
            raise _network_error(e) from e

        if file.state in (types.FileState.PROCESSING, types.FileState.FAILED):
            await self._delete(file.name)
            raise AIError("AI không đọc được tệp này.")
        return file

    async def _delete(self, name: str) -> None:
        try:
            await self.client.aio.files.delete(name=name)
        except (errors.APIError, httpx.TransportError) as e:
            # Not fatal, uploaded files expire after 48 hours anyway
            logger.warning("Gemini file %s was not deleted: %r", name, e)


class GeminiQuizGenerator(_GeminiRunner):
    async def generate_quiz(
        self, source: SourceContent, options: GenerationOptions, existing: list[str] | None = None
    ) -> GenerationResult:
        """`existing` lists the questions already made, when only the missing ones are asked for."""
        async with self.source_part(source) as part:
            parsed, usage = await self.generate_structured(
                contents=[part, build_quiz_prompt(options, source.title, existing)],
                system_instruction=QUIZ_SYSTEM_PROMPT,
                response_schema=GeneratedQuiz,
                temperature=0.7,
            )
        return GenerationResult(parsed, usage)


class GeminiMaterialChat(_GeminiRunner):
    # Questions about a material usually come one after another
    keep_files = True

    async def answer_question(
        self,
        source: SourceContent,
        filename: str,
        question: str,
        history: list[tuple[str, str]],
    ) -> ChatGenerationResult:
        async with self.source_part(source) as part:
            parsed, usage = await self.generate_structured(
                contents=[part, build_chat_prompt(filename, question, history)],
                system_instruction=CHAT_SYSTEM_PROMPT,
                response_schema=GeneratedChatReply,
                temperature=0.3,
            )
        return ChatGenerationResult(parsed, usage)


def _network_error(e: httpx.TransportError) -> AIError:
    # The SDK only turns error responses into APIError, failed connections and timeouts
    # come straight from httpx
    if isinstance(e, httpx.ReadTimeout):
        return AIError("AI phản hồi quá lâu, vui lòng thử lại sau.")
    return AIError("Không kết nối được tới AI, vui lòng thử lại sau.")


def _usage(model: str, response: types.GenerateContentResponse) -> TokenUsage:
    meta = response.usage_metadata
    if meta is None:
        return TokenUsage(model=model)
    return TokenUsage(
        model=model,
        prompt_tokens=meta.prompt_token_count or 0,
        output_tokens=(meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0),
        total_tokens=meta.total_token_count or 0,
    )


def _runner_args() -> tuple[str, list[str], int, str]:
    settings = get_settings()
    models = [settings.gemini_model, *settings.gemini_fallback_models]
    return (
        settings.gemini_api_key,
        models,
        settings.gemini_timeout_seconds,
        settings.gemini_thinking_level,
    )


@lru_cache
def get_quiz_generator() -> QuizGenerator:
    return GeminiQuizGenerator(*_runner_args())


@lru_cache
def get_material_chat_responder() -> MaterialChatResponder:
    return GeminiMaterialChat(*_runner_args())
