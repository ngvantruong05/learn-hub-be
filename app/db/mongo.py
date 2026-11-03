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
