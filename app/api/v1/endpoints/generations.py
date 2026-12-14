from functools import partial
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Form, Response, UploadFile, status
from starlette.concurrency import run_in_threadpool

from app.api.deps import CurrentUser, GenerationServiceDep, MaterialServiceDep
from app.api.uploads import read_upload, upload_body_limit
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.schemas.generation import Generation, GenerationOptions, Language, SourceType
from app.schemas.quiz import Difficulty, QuestionType
from app.services.documents.extractors import check_upload, from_file, from_link, from_text
from app.services.documents.validation import IMAGE_MIME_TYPES
from app.services.documents.web import check_url
from app.services.generation_service import make_source_key
from app.services.material_service import MaterialService

router = APIRouter(prefix="/quiz-generations", tags=["quiz generations"])


@router.post(
    "",
    response_model=Generation,
    status_code=status.HTTP_202_ACCEPTED,
    max_body_size=upload_body_limit(get_settings().max_upload_mb),
)
async def create_generation(
    response: Response,
    current_user: CurrentUser,
    service: GenerationServiceDep,
    materials: MaterialServiceDep,
    background_tasks: BackgroundTasks,
    file: UploadFile | None = None,
    text: Annotated[str | None, Form()] = None,
    url: Annotated[str | None, Form(max_length=2000)] = None,
    material_id: Annotated[str | None, Form()] = None,
    question_count: Annotated[int, Form(ge=1, le=50)] = 10,
    question_types: Annotated[list[QuestionType] | None, Form()] = None,
    difficulty: Annotated[Difficulty, Form()] = Difficulty.MEDIUM,
    language: Annotated[Language, Form()] = Language.AUTO,
    is_public: Annotated[bool, Form()] = False,
    force_new: Annotated[bool, Form()] = False,
):
    """Starts generating a quiz from exactly one source: a file, a text, a link or a
    stored material.
    Send `question_types` several times to mix question types.

    Sending the same material with the same options again within a day returns the
    earlier job (status 200) instead of calling the AI again, unless `force_new` is set."""
    options = GenerationOptions(
        question_count=question_count,
        question_types=list(dict.fromkeys(question_types or [QuestionType.MULTIPLE_CHOICE])),
        difficulty=difficulty,
        language=language,
        is_public=is_public,
    )

    provided = [s for s in (file, text, url, material_id) if s]
    if len(provided) != 1:
        raise AppError("Hãy chọn đúng một nguồn: tệp, văn bản, liên kết hoặc tài liệu đã lưu.")

    # Cheap checks run now so the user gets an immediate error, extraction runs later
    if file is not None:
        settings = get_settings()
        filename = file.filename or ""
        data = await read_upload(file, settings.max_upload_mb)
        ext = await run_in_threadpool(check_upload, filename, data, settings.max_document_pages)
        source_type = SourceType.IMAGE if ext in IMAGE_MIME_TYPES else SourceType.FILE
        source_name = filename
        load_source = partial(from_file, filename, data)
        source_key = make_source_key("file", data, options)
    elif text:
        source = from_text(text)
        source_type, source_name = SourceType.TEXT, None
        load_source = partial(_ready, source)
        source_key = make_source_key("text", source.text.encode(), options)
    elif material_id:
        material = await materials.get(material_id, current_user.uid)
        is_image = material.extension in IMAGE_MIME_TYPES
        source_type = SourceType.IMAGE if is_image else SourceType.FILE
        source_name = material.filename
        load_source = partial(_load_material, materials, material_id, current_user.uid)
        source_key = make_source_key("material", material_id.encode(), options)
    else:
        check_url(url)
        source_type, source_name = SourceType.LINK, url
        load_source = partial(from_link, url)
        source_key = make_source_key("link", url.strip().encode(), options)

    generation, created = await service.start(
        current_user.uid, source_type, source_name, source_key, options, force_new
    )
    if created:
        background_tasks.add_task(
            service.run, generation.id, current_user.uid, options, load_source
        )
    else:
        response.status_code = status.HTTP_200_OK
    return generation


@router.get("", response_model=list[Generation])
async def list_generations(current_user: CurrentUser, service: GenerationServiceDep):
    return await service.list_recent(current_user.uid)


@router.get("/{generation_id}", response_model=Generation)
async def get_generation(
    generation_id: str, current_user: CurrentUser, service: GenerationServiceDep
):
    return await service.get(generation_id, current_user.uid)


async def _ready(source):
    return source


async def _load_material(materials: MaterialService, material_id: str, viewer_id: str):
    _, source = await materials.load_source(material_id, viewer_id)
    return source
