from datetime import datetime
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, Field, model_validator


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class Category(StrEnum):
    MATHEMATICS = "mathematics"
    PHYSICS = "physics"
    CHEMISTRY = "chemistry"
    BIOLOGY = "biology"
    HISTORY = "history"
    GEOGRAPHY = "geography"
    ENGLISH = "english"
    LITERATURE = "literature"
    INFORMATICS = "informatics"
    CIVICS = "civics"
    TECHNOLOGY = "technology"
    ASTRONOMY = "astronomy"
    PROGRAMMING = "programming"
    PSYCHOLOGY = "psychology"
    PHILOSOPHY = "philosophy"
    ECONOMICS = "economics"
    POLITICS = "politics"
    ART = "art"
    MUSIC = "music"
    SPORTS = "sports"
    OTHERS = "others"


class QuizScope(StrEnum):
    ALL = "all"
    MINE = "mine"
    PUBLIC = "public"


class QuizSort(StrEnum):
    NEWEST = "newest"
    OLDEST = "oldest"
    TITLE_ASC = "title_asc"
    TITLE_DESC = "title_desc"


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    options: list[str] = Field(min_length=2, max_length=6)
    answer: int = Field(ge=0)
    explanation: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def check_answer_index(self) -> Self:
        if self.answer >= len(self.options):
            raise ValueError("answer must be a valid index of options")
        return self


class QuizBase(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    categories: list[Category] = Field(default_factory=list, max_length=5)
    difficulty: Difficulty = Difficulty.MEDIUM
    is_public: bool = False


class QuizCreate(QuizBase):
    questions: list[Question] = Field(min_length=1, max_length=100)


class QuizUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    categories: list[Category] | None = Field(default=None, max_length=5)
    difficulty: Difficulty | None = None
    is_public: bool | None = None
    questions: list[Question] | None = Field(default=None, min_length=1, max_length=100)


class QuizSummary(QuizBase):
    id: str
    owner_id: str
    question_count: int
    created_at: datetime
    updated_at: datetime


class Quiz(QuizSummary):
    questions: list[Question]


class QuizPage(BaseModel):
    items: list[QuizSummary]
    total: int
    page: int
    page_size: int
