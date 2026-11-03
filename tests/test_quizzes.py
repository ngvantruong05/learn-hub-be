from app.repositories.quiz_repository import QuizFilter, build_query
from app.schemas.quiz import Category, Difficulty, QuizScope

URL = "/api/v1/quizzes"


def quiz_payload(**overrides):
    payload = {
        "title": "Newton's laws",
        "description": "Basic mechanics",
        "categories": ["physics"],
        "difficulty": "easy",
        "is_public": False,
        "questions": [
            {
                "type": "multiple_choice",
                "question": "What is the unit of force?",
                "options": ["Joule", "Newton", "Watt", "Pascal"],
                "answer": 1,
                "explanation": "Force is measured in newtons.",
            }
        ],
    }
    payload.update(overrides)
    return payload


def test_create_quiz(client):
    response = client.post(URL, json=quiz_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["owner_id"] == "user-1"
    assert body["question_count"] == 1
    assert body["questions"][0]["answer"] == 1


def test_create_quiz_rejects_answer_out_of_range(client):
    payload = quiz_payload()
    payload["questions"][0]["answer"] = 4

    response = client.post(URL, json=payload)
    assert response.status_code == 422


def test_create_quiz_with_every_question_type(client):
    questions = [
        quiz_payload()["questions"][0],
        {"type": "true_false", "question": "Force is measured in joules.", "answer": False},
        {
            "type": "fill_blank",
            "question": "The SI unit of force is the ___.",
            "accepted_answers": ["newton", "N"],
        },
        {
            "type": "short_answer",
            "question": "State Newton's first law.",
            "sample_answers": ["An object keeps its state of motion unless a force acts on it."],
            "source_excerpt": "An object at rest stays at rest...",
            "source_page": 3,
        },
    ]

    response = client.post(URL, json=quiz_payload(questions=questions))

    assert response.status_code == 201
    body = response.json()
    assert [q["type"] for q in body["questions"]] == [
        "multiple_choice",
        "true_false",
        "fill_blank",
        "short_answer",
    ]
    assert body["questions"][3]["source_page"] == 3


def test_create_quiz_rejects_invalid_typed_questions(client):
    no_blank = {"type": "fill_blank", "question": "No blank here", "accepted_answers": ["x"]}
    no_samples = {"type": "short_answer", "question": "Why?", "sample_answers": []}
    unknown = {"type": "essay", "question": "Write"}

    for question in (no_blank, no_samples, unknown):
        response = client.post(URL, json=quiz_payload(questions=[question]))
        assert response.status_code == 422


def test_create_quiz_respects_limit(client, max_quizzes):
    for _ in range(max_quizzes):
        client.post(URL, json=quiz_payload())

    response = client.post(URL, json=quiz_payload())
    assert response.status_code == 403


def test_private_quiz_hidden_from_others(client, session):
    quiz_id = client.post(URL, json=quiz_payload()).json()["id"]

    session.login_as("user-2")
    assert client.get(f"{URL}/{quiz_id}").status_code == 404


def test_public_quiz_readable_but_not_editable_by_others(client, session):
    quiz_id = client.post(URL, json=quiz_payload(is_public=True)).json()["id"]

    session.login_as("user-2")
    assert client.get(f"{URL}/{quiz_id}").status_code == 200
    assert client.patch(f"{URL}/{quiz_id}", json={"title": "Hacked"}).status_code == 403
    assert client.delete(f"{URL}/{quiz_id}").status_code == 403


def test_update_quiz(client):
    quiz_id = client.post(URL, json=quiz_payload()).json()["id"]
    questions = quiz_payload()["questions"] * 2

    response = client.patch(f"{URL}/{quiz_id}", json={"title": "Updated", "questions": questions})

    assert response.status_code == 200
    assert response.json()["title"] == "Updated"
    assert response.json()["question_count"] == 2


def test_delete_quiz(client):
    quiz_id = client.post(URL, json=quiz_payload()).json()["id"]

    assert client.delete(f"{URL}/{quiz_id}").status_code == 204
    assert client.get(f"{URL}/{quiz_id}").status_code == 404


def test_get_unknown_quiz(client):
    assert client.get(f"{URL}/not-an-id").status_code == 404


def test_search_scopes_and_filters(client, session):
    client.post(URL, json=quiz_payload(title="My private physics"))
    client.post(
        URL,
        json=quiz_payload(
            title="My public chemistry", is_public=True, categories=["chemistry"], difficulty="hard"
        ),
    )
    session.login_as("user-2")
    client.post(URL, json=quiz_payload(title="Other private"))
    client.post(URL, json=quiz_payload(title="Other public", is_public=True))

    session.login_as("user-1")
    all_titles = {q["title"] for q in client.get(URL).json()["items"]}
    assert all_titles == {"My private physics", "My public chemistry", "Other public"}

    mine = client.get(URL, params={"scope": "mine"}).json()
    assert mine["total"] == 2

    public = client.get(URL, params={"scope": "public"}).json()
    assert {q["title"] for q in public["items"]} == {"My public chemistry", "Other public"}

    hard = client.get(URL, params={"difficulty": "hard"}).json()
    assert [q["title"] for q in hard["items"]] == ["My public chemistry"]

    searched = client.get(URL, params={"q": "PHYSICS"}).json()
    assert [q["title"] for q in searched["items"]] == ["My private physics"]
    assert "questions" not in searched["items"][0]


def test_search_pagination(client):
    for title in ["A", "B", "C"]:
        client.post(URL, json=quiz_payload(title=title))

    response = client.get(URL, params={"sort": "title_asc", "page": 2, "page_size": 2}).json()

    assert response["total"] == 3
    assert [q["title"] for q in response["items"]] == ["C"]


def test_build_query():
    query = build_query(
        QuizFilter(
            viewer_id="u1",
            scope=QuizScope.ALL,
            search="a.b",
            category=Category.PHYSICS,
            difficulty=Difficulty.HARD,
        )
    )

    assert query["$or"] == [{"owner_id": "u1"}, {"is_public": True}]
    assert query["title"] == {"$regex": r"a\.b", "$options": "i"}
    assert query["categories"] == "physics"
    assert query["difficulty"] == "hard"
    assert build_query(QuizFilter(viewer_id="u1", scope=QuizScope.MINE)) == {"owner_id": "u1"}
