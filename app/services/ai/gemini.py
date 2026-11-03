import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

from google import genai
from google.genai import errors, types

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.schemas.generation import GeneratedQuiz, GenerationOptions, TokenUsage
from app.services.ai.prompts import QUIZ_SYSTEM_PROMPT, build_quiz_prompt
from app.services.documents.content import SourceContent

logger = logging.getLogger(__name__)

# Overloaded or temporarily failing model, worth trying the next one
RETRYABLE_STATUS_CODES = {429, 500, 503, 504}
# Extra attempts on the same model when the JSON comes back broken
INVALID_RESPONSE_RETRIES = 1


class AIError(AppError):
    status_code = 502


@dataclass
class GenerationResult:
    quiz: GeneratedQuiz
    usage: TokenUsage


class QuizGenerator(Protocol):
    async def generate_quiz(
        self, source: SourceContent, options: GenerationOptions
    ) -> GenerationResult: ...


class GeminiQuizGenerator:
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

    async def generate_quiz(
        self, source: SourceContent, options: GenerationOptions
    ) -> GenerationResult:
        if source.data is not None:
            material = types.Part.from_bytes(data=source.data, mime_type=source.mime_type)
        else:
            material = types.Part.from_text(text=source.text)

        config = types.GenerateContentConfig(
            system_instruction=QUIZ_SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_schema=GeneratedQuiz,
            temperature=0.7,
            thinking_config=self.thinking,
        )
        contents = [material, build_quiz_prompt(options, source.title)]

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
                        raise AIError("The AI could not process this material") from e
                    quota_hit = quota_hit or e.code == 429
                    break

                if isinstance(response.parsed, GeneratedQuiz):
                    return GenerationResult(response.parsed, _usage(model, response))
                logger.warning("Gemini model %s returned invalid JSON", model)
                invalid_response = True

        if invalid_response:
            raise AIError("The AI returned an invalid response, please try again")
        if quota_hit:
            raise AIError("The free AI quota is used up for now, please try again later")
        raise AIError("The AI service is busy, please try again later")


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


@lru_cache
def get_quiz_generator() -> QuizGenerator:
    settings = get_settings()
    models = [settings.gemini_model, *settings.gemini_fallback_models]
    return GeminiQuizGenerator(
        settings.gemini_api_key,
        models,
        settings.gemini_timeout_seconds,
        settings.gemini_thinking_level,
    )
