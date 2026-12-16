from pydantic import TypeAdapter, ValidationError

from app.core.exceptions import AppError
from app.schemas.generation import GeneratedQuestion, GeneratedQuiz, GenerationOptions
from app.schemas.quiz import Question, QuestionType, QuizCreate
from app.services.ai.formulas import repair_formulas, unwrap_formula

question_adapter = TypeAdapter(Question)


def to_quiz(replies: list[GeneratedQuiz], options: GenerationOptions) -> QuizCreate:
    """Turns the raw AI output into a valid quiz. The first reply names the quiz, later
    ones only add the questions that were missing."""
    questions = collect_questions(replies, options)
    if not questions:
        raise AppError("AI không tạo được câu hỏi nào từ tài liệu này.")

    first = replies[0]
    return QuizCreate(
        title=(first.title.strip() or "Untitled quiz")[:200],
        description=first.description.strip()[:2000] or None,
        categories=list(dict.fromkeys(first.categories))[:5],
        difficulty=options.difficulty,
        is_public=options.is_public,
        questions=questions[: options.question_count],
    )


def collect_questions(replies: list[GeneratedQuiz], options: GenerationOptions) -> list[Question]:
    """The valid questions of the requested types, dropping broken or repeated ones."""
    allowed = set(options.question_types)
    questions, seen = [], set()

    for item in (item for reply in replies for item in reply.questions):
        if item.type not in allowed:
            continue
        key = " ".join(item.question.lower().split())
        if key in seen:
            continue
        question = to_question(item)
        if question is not None:
            seen.add(key)
            questions.append(question)
    return questions


def to_question(item: GeneratedQuestion) -> Question | None:
    data = {
        "type": item.type,
        "question": repair_formulas(item.question),
        "explanation": repair_formulas(item.explanation) or None,
        "source_excerpt": (item.source_excerpt or "")[:500] or None,
        "source_page": item.source_page if item.source_page and item.source_page > 0 else None,
    }

    match item.type:
        case QuestionType.MULTIPLE_CHOICE:
            options = _clean_list(item.options)
            data.update(
                options=[repair_formulas(o) for o in options],
                answer=_correct_index(item, options),
            )
        case QuestionType.TRUE_FALSE:
            data["answer"] = item.is_true
        case QuestionType.FILL_BLANK:
            answers = [unwrap_formula(a) for a in item.answers or []]
            data["accepted_answers"] = _clean_list(answers)[:10]
        case QuestionType.SHORT_ANSWER:
            data["sample_answers"] = [repair_formulas(a) for a in _clean_list(item.answers)][:5]

    try:
        return question_adapter.validate_python(data)
    except ValidationError:
        return None


def _correct_index(item: GeneratedQuestion, options: list[str]) -> int | None:
    """`correct_option` counts the options as the AI wrote them, so it has to move when a
    blank or repeated one before it was dropped."""
    written, index = item.options or [], item.correct_option
    if index is None or not 0 <= index < len(written):
        return None
    correct = written[index].strip()
    return options.index(correct) if correct in options else None


def _clean_list(values: list[str] | None) -> list[str]:
    return list(dict.fromkeys(v.strip() for v in values or [] if v and v.strip()))
