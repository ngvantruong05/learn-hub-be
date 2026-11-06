import unicodedata
from typing import Any

from app.core.exceptions import ValidationAppError
from app.schemas.quiz import QuestionType


def normalize_answer(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def strip_diacritics(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.replace("đ", "d"))
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def matches_accepted(value: str, accepted: list[str]) -> bool:
    """Ignores case, extra spaces and diacritics, so "quang hop" matches "Quang hợp"."""
    answer = strip_diacritics(normalize_answer(value))
    return any(answer == strip_diacritics(normalize_answer(a)) for a in accepted)


def grade(question: dict[str, Any], value: bool | int | str) -> bool | None:
    """Returns whether the answer is correct, or None for questions graded by the learner."""
    match question["type"]:
        case QuestionType.MULTIPLE_CHOICE:
            # bool is a subclass of int, so true must not pass as option 1
            if type(value) is not int or not 0 <= value < len(question["options"]):
                raise ValidationAppError("Answer must be a valid option index")
            return value == question["answer"]
        case QuestionType.TRUE_FALSE:
            if type(value) is not bool:
                raise ValidationAppError("Answer must be true or false")
            return value == question["answer"]
        case QuestionType.FILL_BLANK:
            _require_text(value)
            return matches_accepted(value, question["accepted_answers"])
        case _:
            _require_text(value)
            return None


def _require_text(value: bool | int | str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValidationAppError("Answer must be non-empty text")
    if len(value) > 2000:
        raise ValidationAppError("Answer is too long")


def calculate_score(questions: list[dict[str, Any]], responses: list[dict | None]) -> dict:
    """Short answers are compared by the learner, so they do not count towards the score."""
    gradable = [
        (question, response)
        for question, response in zip(questions, responses, strict=True)
        if question["type"] != QuestionType.SHORT_ANSWER
    ]
    correct = sum(1 for _, response in gradable if response and response["is_correct"])
    score = round(correct / len(gradable) * 100, 1) if gradable else None
    return {"correct_count": correct, "gradable_count": len(gradable), "score": score}
