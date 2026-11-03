from datetime import UTC, datetime
from typing import Any

from pymongo import DESCENDING
from pymongo.asynchronous.database import AsyncDatabase

from app.repositories.quiz_repository import serialize, to_object_id
from app.schemas.generation import GenerationStatus

ACTIVE_STATUSES = [GenerationStatus.PENDING.value, GenerationStatus.PROCESSING.value]


class GenerationRepository:
    def __init__(self, db: AsyncDatabase):
        self.collection = db.quiz_generations

    async def insert(self, data: dict[str, Any]) -> dict[str, Any]:
        result = await self.collection.insert_one(data)
        data["_id"] = result.inserted_id
        return serialize(data)

    async def get(self, generation_id: str, owner_id: str) -> dict[str, Any] | None:
        oid = to_object_id(generation_id)
        if oid is None:
            return None
        return serialize(await self.collection.find_one({"_id": oid, "owner_id": owner_id}))

    async def list_recent(self, owner_id: str, limit: int) -> list[dict[str, Any]]:
        cursor = (
            self.collection.find({"owner_id": owner_id}).sort("created_at", DESCENDING).limit(limit)
        )
        return [serialize(doc) async for doc in cursor]

    async def count_active(self, owner_id: str) -> int:
        return await self.collection.count_documents(
            {"owner_id": owner_id, "status": {"$in": ACTIVE_STATUSES}}
        )

    async def count_billable_since(self, owner_id: str, since: datetime) -> int:
        """Counts jobs that reached the AI or may still do so; early failures are free."""
        return await self.collection.count_documents(
            {
                "owner_id": owner_id,
                "created_at": {"$gte": since},
                "$or": [
                    {"status": {"$ne": GenerationStatus.FAILED.value}},
                    {"usage": {"$ne": None}},
                ],
            }
        )

    async def find_reusable(
        self, owner_id: str, source_key: str, since: datetime
    ) -> dict[str, Any] | None:
        doc = await self.collection.find_one(
            {
                "owner_id": owner_id,
                "source_key": source_key,
                "created_at": {"$gte": since},
                "status": {"$ne": GenerationStatus.FAILED.value},
            },
            sort=[("created_at", DESCENDING)],
        )
        return serialize(doc)

    async def set_status(self, generation_id: str, status: GenerationStatus, **fields) -> None:
        await self.set_fields(generation_id, status=status.value, **fields)

    async def set_fields(self, generation_id: str, **fields) -> None:
        await self.collection.update_one(
            {"_id": to_object_id(generation_id)},
            {"$set": {"updated_at": datetime.now(UTC), **fields}},
        )

    async def fail_unfinished(self, reason: str) -> int:
        result = await self.collection.update_many(
            {"status": {"$in": ACTIVE_STATUSES}},
            {
                "$set": {
                    "status": GenerationStatus.FAILED.value,
                    "error": reason,
                    "updated_at": datetime.now(UTC),
                }
            },
        )
        return result.modified_count
