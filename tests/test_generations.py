from factories import make_docx, make_png, make_scanned_pdf, make_text_pdf

from app.services.ai.gemini import AIError

URL = "/api/v1/quiz-generations"


def generate(client, **kwargs):
    response = client.post(URL, **kwargs)
    assert response.status_code == 202, response.text
    return client.get(f"{URL}/{response.json()['id']}").json()


def test_generate_from_text(client, quiz_generator):
    generation = generate(client, data={"text": "Newton's first law...", "question_count": 5})

    assert generation["status"] == "completed"
    assert generation["source_type"] == "text"
    assert generation["extraction"]["method"] == "text"
    assert generation["usage"] == {
        "model": "fake",
        "prompt_tokens": 10,
        "output_tokens": 0,
        "total_tokens": 30,
    }

    quiz = client.get(f"/api/v1/quizzes/{generation['quiz_id']}").json()
    assert quiz["title"] == "Generated quiz"
    assert quiz["question_count"] == 5
    assert quiz["categories"] == ["physics"]
    assert quiz["questions"][0]["source_excerpt"] == "Quoted text"
    assert quiz_generator.calls[0][0].text == "Newton's first law..."


def test_generate_mixed_question_types(client):
    data = {
        "text": "Some material",
        "question_count": 8,
        "question_types": ["multiple_choice", "true_false", "fill_blank", "short_answer"],
    }
    generation = generate(client, data=data)

    quiz = client.get(f"/api/v1/quizzes/{generation['quiz_id']}").json()
    types = [q["type"] for q in quiz["questions"]]
    assert quiz["question_count"] == 8
    assert set(types) == {"multiple_choice", "true_false", "fill_blank", "short_answer"}

    fill_blank = next(q for q in quiz["questions"] if q["type"] == "fill_blank")
    assert fill_blank["accepted_answers"] == ["one", "One"]


def test_unrequested_types_are_dropped(client):
    generation = generate(client, data={"text": "Some material", "question_count": 3})

    quiz = client.get(f"/api/v1/quizzes/{generation['quiz_id']}").json()
    assert {q["type"] for q in quiz["questions"]} == {"multiple_choice"}


def test_text_pdf_is_extracted_with_page_markers(client, quiz_generator):
    pdf = make_text_pdf(["Chapter one is about cells. " * 5, "Chapter two is about DNA. " * 5])
    generation = generate(client, files={"file": ("bio.pdf", pdf, "application/pdf")})

    assert generation["extraction"]["method"] == "pdf_text"
    assert generation["extraction"]["pages"] == 2
    source = quiz_generator.calls[0][0]
    assert source.data is None
    assert "[Page 1]" in source.text and "[Page 2]" in source.text


def test_scanned_pdf_is_sent_natively(client, quiz_generator):
    pdf = make_scanned_pdf(page_count=3)
    generation = generate(
        client, files={"file": ("scan.pdf", pdf, "application/pdf")}, data={"difficulty": "hard"}
    )

    assert generation["source_name"] == "scan.pdf"
    assert generation["extraction"] == {
        "method": "pdf_native",
        "pages": 3,
        "chars": None,
        "truncated": False,
    }
    source, options = quiz_generator.calls[0]
    assert source.mime_type == "application/pdf"
    assert options.difficulty == "hard"


def test_docx_keeps_order_headings_and_tables(client, quiz_generator):
    generate(client, files={"file": ("lesson.docx", make_docx(), "")})

    assert quiz_generator.calls[0][0].text == (
        "## Photosynthesis\n"
        "Plants turn light into chemical energy.\n"
        "Stage | Place\n"
        "Calvin cycle | Stroma\n\n"
        "Oxygen is released as a by-product."
    )


def test_generate_from_image(client, quiz_generator):
    generation = generate(client, files={"file": ("page.PNG", make_png(), "image/png")})

    assert generation["source_type"] == "image"
    assert quiz_generator.calls[0][0].mime_type == "image/png"


def test_rejects_unsupported_file(client):
    files = {"file": ("virus.exe", b"MZ", "application/octet-stream")}
    response = client.post(URL, files=files)

    assert response.status_code == 422
    assert "Unsupported file type" in response.json()["detail"]


def test_rejects_disguised_file(client):
    files = {"file": ("notes.pdf", b"MZ\x90\x00 not a pdf", "application/pdf")}
    response = client.post(URL, files=files)

    assert response.status_code == 422
    assert response.json()["detail"] == "File content does not match its extension"


def test_requires_exactly_one_source(client):
    assert client.post(URL, data={}).status_code == 400
    both = client.post(URL, data={"text": "abc", "url": "https://example.com"})
    assert both.status_code == 400


def test_rejects_non_http_link_immediately(client):
    response = client.post(URL, data={"url": "file:///etc/passwd"})
    assert response.status_code == 422


def test_private_link_is_blocked(client):
    generation = generate(client, data={"url": "http://127.0.0.1:8000/admin"})

    assert generation["status"] == "failed"
    assert generation["error"] == "This link is not allowed"


def test_ai_failure_is_reported(client, quiz_generator):
    quiz_generator.error = AIError("The AI service is busy, please try again later")

    generation = generate(client, data={"text": "Some material"})

    assert generation["status"] == "failed"
    assert generation["quiz_id"] is None
    assert "busy" in generation["error"]


def test_generation_respects_quiz_limit(client, max_quizzes):
    for i in range(max_quizzes):
        client.post(URL, data={"text": f"Material {i}"})

    assert client.post(URL, data={"text": "More material"}).status_code == 403


def test_same_request_reuses_previous_job(client, quiz_generator):
    first = client.post(URL, data={"text": "Same material", "question_count": 3})
    again = client.post(URL, data={"text": "Same material", "question_count": 3})

    assert first.status_code == 202
    assert again.status_code == 200
    assert again.json()["id"] == first.json()["id"]
    assert len(quiz_generator.calls) == 1


def test_different_options_or_force_new_call_the_ai_again(client, quiz_generator):
    client.post(URL, data={"text": "Same material", "question_count": 3})
    other = client.post(URL, data={"text": "Same material", "question_count": 4})
    forced = client.post(
        URL, data={"text": "Same material", "question_count": 3, "force_new": True}
    )

    assert other.status_code == 202
    assert forced.status_code == 202
    assert len(quiz_generator.calls) == 3


def test_reuse_skips_deleted_quiz(client, quiz_generator):
    generation = generate(client, data={"text": "Same material"})
    client.delete(f"/api/v1/quizzes/{generation['quiz_id']}")

    again = client.post(URL, data={"text": "Same material"})

    assert again.status_code == 202
    assert again.json()["id"] != generation["id"]
    assert len(quiz_generator.calls) == 2


def test_daily_limit(client, quiz_repository, generation_repository):
    # Early failures, like a blocked link, do not use the AI and are not counted
    client.post(URL, data={"url": "http://127.0.0.1/a"})
    for i in range(5):
        response = client.post(URL, data={"text": f"Material {i}"})
        assert response.status_code == 202
        quiz_repository.quizzes.clear()

    response = client.post(URL, data={"text": "One more"})
    assert response.status_code == 429
    assert "Daily limit" in response.json()["detail"]


def test_active_jobs_limit(client, generation_repository):
    first = client.post(URL, data={"text": "Material 1"}).json()
    second = client.post(URL, data={"text": "Material 2"}).json()
    for generation in (first, second):
        generation_repository.generations[generation["id"]]["status"] = "processing"

    response = client.post(URL, data={"text": "Material 3"})
    assert response.status_code == 429


def test_long_material_is_trimmed_to_question_count(client, quiz_generator):
    paragraphs = "\n\n".join(f"Paragraph {i}. " + "word " * 300 for i in range(40))

    one_question = generate(client, data={"text": paragraphs, "question_count": 1})
    many_questions = generate(client, data={"text": paragraphs, "question_count": 20})

    assert one_question["extraction"]["chars"] <= 10_000
    assert one_question["extraction"]["truncated"] is True
    assert 10_000 < many_questions["extraction"]["chars"] <= 50_000


def test_generations_are_private(client, session):
    generation_id = client.post(URL, data={"text": "Some material"}).json()["id"]

    session.login_as("user-2")
    assert client.get(f"{URL}/{generation_id}").status_code == 404
    assert client.get(URL).json() == []
