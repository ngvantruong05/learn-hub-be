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

    max_quizzes_per_user: int = 100


@lru_cache
def get_settings() -> Settings:
    return Settings()
