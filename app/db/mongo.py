from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import Settings


def create_client(settings: Settings) -> AsyncMongoClient:
    return AsyncMongoClient(settings.mongo_uri, tz_aware=True)


async def create_indexes(db: AsyncDatabase) -> None:
    await db.users.create_index(
        [("username", ASCENDING)],
        unique=True,
        partialFilterExpression={"username": {"$type": "string"}},
    )
    await db.quizzes.create_index([("owner_id", ASCENDING), ("created_at", DESCENDING)])
    await db.quizzes.create_index([("is_public", ASCENDING), ("created_at", DESCENDING)])
    await db.quiz_generations.create_index([("owner_id", ASCENDING), ("created_at", DESCENDING)])
    await db.quiz_generations.create_index(
        [("owner_id", ASCENDING), ("source_key", ASCENDING), ("created_at", DESCENDING)]
    )
    await db.materials.create_index([("owner_id", ASCENDING), ("created_at", DESCENDING)])
    await db.materials.create_index([("is_public", ASCENDING), ("created_at", DESCENDING)])
    await db.materials.create_index(
        [("owner_id", ASCENDING), ("content_hash", ASCENDING)], unique=True
    )
    await db.attempts.create_index([("owner_id", ASCENDING), ("started_at", DESCENDING)])
    # A learner has at most one unfinished attempt per quiz
    await db.attempts.create_index(
        [("owner_id", ASCENDING), ("quiz_id", ASCENDING)],
        unique=True,
        partialFilterExpression={"status": "in_progress"},
    )
    await db.material_chat_messages.create_index(
        [
            ("owner_id", ASCENDING),
            ("material_id", ASCENDING),
            ("hidden", ASCENDING),
            ("created_at", ASCENDING),
        ]
    )
    await db.material_chat_messages.create_index(
        [("owner_id", ASCENDING), ("role", ASCENDING), ("created_at", DESCENDING)]
    )
