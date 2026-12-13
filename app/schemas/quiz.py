from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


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


class QuestionType(StrEnum):
    MULTIPLE_CHOICE = "multiple_choice"
    TRUE_FALSE = "true_false"
    FILL_BLANK = "fill_blank"
    SHORT_ANSWER = "short_answer"


BLANK_MARKER = "___"


class QuestionBase(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=1000)
    explanation: str | None = Field(default=None, max_length=2000)
    # Quote and page from the material the question is based on
    source_excerpt: str | None = Field(default=None, max_length=500)
    source_page: int | None = Field(default=None, ge=1)


class MultipleChoiceQuestion(QuestionBase):
    type: Literal[QuestionType.MULTIPLE_CHOICE] = QuestionType.MULTIPLE_CHOICE
    options: list[Annotated[str, Field(min_length=1, max_length=500)]] = Field(
        min_length=2, max_length=6
    )
    answer: int = Field(ge=0)

    @model_validator(mode="after")
    def check_answer_index(self) -> Self:
        if self.answer >= len(self.options):
            raise ValueError("answer must be a valid index of options")
        return self


class TrueFalseQuestion(QuestionBase):
    type: Literal[QuestionType.TRUE_FALSE] = QuestionType.TRUE_FALSE
    answer: bool


class FillBlankQuestion(QuestionBase):
    type: Literal[QuestionType.FILL_BLANK] = QuestionType.FILL_BLANK
    accepted_answers: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(
        min_length=1, max_length=10
    )

    @model_validator(mode="after")
    def check_blank(self) -> Self:
        if BLANK_MARKER not in self.question:
            raise ValueError(f"question must contain a blank marked with {BLANK_MARKER}")
        return self


class ShortAnswerQuestion(QuestionBase):
    """Not graded automatically, learners compare their answer with the samples."""

    type: Literal[QuestionType.SHORT_ANSWER] = QuestionType.SHORT_ANSWER
    sample_answers: list[Annotated[str, Field(min_length=1, max_length=1000)]] = Field(
        min_length=1, max_length=5
    )


Question = Annotated[
    MultipleChoiceQuestion | TrueFalseQuestion | FillBlankQuestion | ShortAnswerQuestion,
    Field(discriminator="type"),
]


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


class QuestionPreview(BaseModel):
    type: QuestionType
    question: str
    options: list[str] | None = None
    source_page: int | None = None


class QuizPreview(QuizSummary):
    """A quiz as other users see it, without the answers."""

    questions: list[QuestionPreview]


class QuizPage(BaseModel):
    items: list[QuizSummary]
    total: int
    page: int
    page_size: int
