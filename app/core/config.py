from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "LearnHub API"
    environment: str = "development"
    api_prefix: str = "/api/v1"

    cors_origins: list[str] = []
    # Flutter web dev server picks a random port
    cors_origin_regex: str | None = r"^http://localhost(:\d+)?$"

    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db_name: str = "learn_hub"

    firebase_project_id: str = ""

    gemini_api_key: str = ""
    # Flash-Lite does not think, answers fastest and gave the same quality in our tests;
    # the bigger models are only used when it is overloaded
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_models: list[str] = ["gemini-3.6-flash", "gemini-3.8-flash"]
    gemini_thinking_level: str = "LOW"
    gemini_timeout_seconds: int = 120

    # Input sent to the AI grows with the number of questions, capped by MAX_TEXT_CHARS
    chars_per_question: int = 2500
    min_source_chars: int = 10_000

    max_generations_per_day: int = 20
    max_active_generations_per_user: int = 2
    max_chat_messages_per_day: int = 50
    max_chat_context_chars: int = 45_000

    # Materials are kept in a private Backblaze B2 bucket, reached through its S3 API
    s3_endpoint_url: str = ""
    s3_region: str = ""
    s3_bucket: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    download_link_seconds: int = 300

    # Materials are sent to the same AI as direct uploads, so they share its size limit
    max_material_mb: int = 50
    max_storage_mb_per_user: int = 500
    max_avatar_mb: int = 2
    # Materials read for chat or quizzes stay in memory up to this size, 0 turns it off
    material_cache_mb: int = 100

    max_quizzes_per_user: int = 100
    # Gemini reads PDFs up to 50 MB, page count is the limit users actually see
    max_upload_mb: int = 50
    max_document_pages: int = 300
    # PDFs with many figures are sent whole so the AI sees them. Each page costs about
    # 560 tokens on top of its text, so longer ones are still read as text.
    max_figure_pdf_pages: int = 60
    max_concurrent_generations: int = 3


@lru_cache
def get_settings() -> Settings:
    return Settings()
