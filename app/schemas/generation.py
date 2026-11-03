from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from app.schemas.quiz import Category, Difficulty, QuestionType


class GenerationStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class SourceType(StrEnum):
    FILE = "file"
    IMAGE = "image"
    TEXT = "text"
    LINK = "link"


class Language(StrEnum):
    AUTO = "auto"
    VI = "vi"
    EN = "en"


class GenerationOptions(BaseModel):
    question_count: int = Field(default=10, ge=1, le=50)
    question_types: list[QuestionType] = Field(
        default=[QuestionType.MULTIPLE_CHOICE], min_length=1, max_length=4
    )
    difficulty: Difficulty = Difficulty.MEDIUM
    language: Language = Language.AUTO
    is_public: bool = False


class ExtractionInfo(BaseModel):
    method: str
    pages: int | None = None
    chars: int | None = None
    truncated: bool = False


class TokenUsage(BaseModel):
    model: str
    prompt_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0


class Generation(BaseModel):
    id: str
    status: GenerationStatus
    source_type: SourceType
    source_name: str | None = None
    options: GenerationOptions
    extraction: ExtractionInfo | None = None
    usage: TokenUsage | None = None
    quiz_id: str | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime


# Flat schema sent to Gemini as structured output. Fields that do not apply to a
# question type are null, the typed Question models are built from it afterwards.
class GeneratedQuestion(BaseModel):
    type: QuestionType
    question: str
    options: list[str] | None = None
    correct_option: int | None = None
    is_true: bool | None = None
    answers: list[str] | None = None
    explanation: str
    source_excerpt: str
    source_page: int | None = None


class GeneratedQuiz(BaseModel):
    title: str
    description: str
    categories: list[Category]
    questions: list[GeneratedQuestion]
