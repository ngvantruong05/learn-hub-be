from datetime import datetime
from typing import Any

from pymongo import DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from app.repositories.quiz_repository import serialize, to_object_id
from app.schemas.attempt import AttemptStatus

IN_PROGRESS = AttemptStatus.IN_PROGRESS.value
SUBMITTED = AttemptStatus.SUBMITTED.value
# The question snapshot is only needed when a single attempt is opened
SUMMARY_PROJECTION = {"questions": 0}


def response_query(
    attempt_id: str, owner_id: str, index: int, only_if_unanswered: bool
) -> dict[str, Any]:
    query: dict[str, Any] = {
        "_id": to_object_id(attempt_id),
        "owner_id": owner_id,
        "status": IN_PROGRESS,
    }
    if only_if_unanswered:
        # Not `None`: on an array of documents that also looks for a field named after the
        # index inside every element, finds it missing and matches answered slots too
        query[f"responses.{index}"] = {"$type": "null"}
    return query


class AttemptRepository:
    def __init__(self, db: AsyncDatabase):
        self.collection = db.attempts

    async def insert(self, data: dict[str, Any]) -> dict[str, Any]:
        result = await self.collection.insert_one(data)
        data["_id"] = result.inserted_id
        return serialize(data)

    async def get(self, attempt_id: str, owner_id: str) -> dict[str, Any] | None:
        oid = to_object_id(attempt_id)
        if oid is None:
            return None
        return serialize(await self.collection.find_one({"_id": oid, "owner_id": owner_id}))

    async def get_in_progress(self, owner_id: str, quiz_id: str) -> dict[str, Any] | None:
        doc = await self.collection.find_one(
            {"owner_id": owner_id, "quiz_id": quiz_id, "status": IN_PROGRESS}
        )
        return serialize(doc)

    async def find(
        self,
        owner_id: str,
        quiz_id: str | None,
        status: AttemptStatus | None,
        skip: int,
        limit: int,
    ) -> tuple[list[dict[str, Any]], int]:
        query: dict[str, Any] = {"owner_id": owner_id}
        if quiz_id:
            query["quiz_id"] = quiz_id
        if status:
            query["status"] = status.value

        cursor = (
            self.collection.find(query, SUMMARY_PROJECTION)
            .sort("started_at", DESCENDING)
            .skip(skip)
            .limit(limit)
        )
        items = [serialize(doc) async for doc in cursor]
        return items, await self.collection.count_documents(query)

    async def find_expired(self, owner_id: str, now: datetime) -> list[dict[str, Any]]:
        cursor = self.collection.find(
            {"owner_id": owner_id, "status": IN_PROGRESS, "expires_at": {"$lte": now}}
        )
        return [serialize(doc) async for doc in cursor]

    async def save_response(
        self,
        attempt_id: str,
        owner_id: str,
        index: int,
        response: dict[str, Any],
        only_if_unanswered: bool,
    ) -> dict[str, Any] | None:
        """Writes a single slot atomically, so concurrent answers never overwrite each other."""
        query = response_query(attempt_id, owner_id, index, only_if_unanswered)
        doc = await self.collection.find_one_and_update(
            query,
            {"$set": {f"responses.{index}": response}},
            return_document=ReturnDocument.AFTER,
        )
        return serialize(doc)

    async def save_self_check(
        self, attempt_id: str, owner_id: str, index: int, correct: bool
    ) -> dict[str, Any] | None:
        doc = await self.collection.find_one_and_update(
            {"_id": to_object_id(attempt_id), "owner_id": owner_id},
            {"$set": {f"responses.{index}.self_correct": correct}},
            return_document=ReturnDocument.AFTER,
        )
        return serialize(doc)

    async def finish(
        self, attempt_id: str, owner_id: str, result: dict[str, Any]
    ) -> dict[str, Any] | None:
        """The status filter makes a double submit harmless: only the first one wins."""
        doc = await self.collection.find_one_and_update(
            {"_id": to_object_id(attempt_id), "owner_id": owner_id, "status": IN_PROGRESS},
            {"$set": {"status": SUBMITTED, **result}},
            return_document=ReturnDocument.AFTER,
        )
        return serialize(doc)

    async def delete(self, attempt_id: str, owner_id: str) -> bool:
        oid = to_object_id(attempt_id)
        if oid is None:
            return False
        result = await self.collection.delete_one({"_id": oid, "owner_id": owner_id})
        return result.deleted_count == 1

    async def stats(self, owner_id: str) -> dict[str, Any]:
        total = await self.collection.count_documents({"owner_id": owner_id})
        cursor = await self.collection.aggregate(
            [
                {"$match": {"owner_id": owner_id, "status": SUBMITTED}},
                {
                    "$group": {
                        "_id": None,
                        "submitted": {"$sum": 1},
                        "average": {"$avg": "$score"},
                        "best": {"$max": "$score"},
                    }
                },
            ]
        )
        rows = await cursor.to_list(length=1)
        row = rows[0] if rows else {}
        return {
            "total_attempts": total,
            "submitted_attempts": row.get("submitted", 0),
            "average_score": row.get("average"),
            "best_score": row.get("best"),
        }
