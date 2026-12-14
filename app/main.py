import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.uploads import MB
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.security import init_firebase
from app.db.mongo import create_client, create_indexes
from app.repositories.generation_repository import GenerationRepository

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

# JSON requests stay far below this, the upload routes allow their own file size
MAX_BODY_BYTES = 4 * MB


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    init_firebase()

    client = create_client(settings)
    app.state.db = client[settings.mongo_db_name]
    await create_indexes(app.state.db)

    # Background jobs live in this process, so anything unfinished was lost on restart
    failed = await GenerationRepository(app.state.db).fail_unfinished(
        "Máy chủ khởi động lại khi đang tạo đề, vui lòng thử lại."
    )
    if failed:
        logger.info("Marked %d unfinished quiz generations as failed", failed)
    app.state.generation_semaphore = asyncio.Semaphore(settings.max_concurrent_generations)

    yield

    await client.close()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        lifespan=lifespan,
        # The API docs are only served while developing
        openapi_url="/openapi.json" if settings.environment == "development" else None,
        max_body_size=MAX_BODY_BYTES,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=settings.cors_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()
