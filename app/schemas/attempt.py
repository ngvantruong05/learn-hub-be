from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, Field, model_validator

from app.schemas.quiz import QuestionType


class AttemptMode(StrEnum):
    PRACTICE = "practice"
    EXAM = "exam"


class AttemptStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"


class AttemptCreate(BaseModel):
    quiz_id: str
    mode: AttemptMode = AttemptMode.PRACTICE
    time_limit_minutes: int | None = Field(default=None, ge=1, le=300)

    @model_validator(mode="after")
    def check_time_limit(self) -> Self:
        if self.time_limit_minutes is not None and self.mode != AttemptMode.EXAM:
            raise ValueError("time_limit_minutes is only available in exam mode")
        return self


class AnswerSubmit(BaseModel):
    # Option index, true/false or text depending on the question type
    value: bool | int | Annotated[str, Field(max_length=2000)]


class SelfCheck(BaseModel):
    correct: bool


class AttemptResponse(BaseModel):
    value: bool | int | str
    is_correct: bool | None = None
    self_correct: bool | None = None
    answered_at: datetime


class AttemptQuestion(BaseModel):
    index: int
    type: QuestionType
    question: str
    options: list[str] | None = None
    response: AttemptResponse | None = None

    # Only present once the learner is allowed to see them
    answer: bool | int | None = None
    accepted_answers: list[str] | None = None
    sample_answers: list[str] | None = None
    explanation: str | None = None
    source_excerpt: str | None = None
    source_page: int | None = None


class AttemptSummary(BaseModel):
    id: str
    quiz_id: str
    quiz_title: str
    mode: AttemptMode
    status: AttemptStatus
    question_count: int
    answered_count: int
    correct_count: int | None = None
    gradable_count: int | None = None
    score: float | None = None
    time_limit_minutes: int | None = None
    expires_at: datetime | None = None
    started_at: datetime
    submitted_at: datetime | None = None


class Attempt(AttemptSummary):
    questions: list[AttemptQuestion]


class AttemptPage(BaseModel):
    items: list[AttemptSummary]
    total: int
    page: int
    page_size: int


class AttemptStats(BaseModel):
    total_attempts: int
    submitted_attempts: int
    average_score: float | None = None
    best_score: float | None = None
