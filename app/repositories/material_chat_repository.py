from datetime import datetime
from typing import Any

from pymongo import DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from app.repositories.quiz_repository import serialize, to_object_id
from app.schemas.material_chat import ChatFeedback, ChatRole


class MaterialChatRepository:
    def __init__(self, db: AsyncDatabase):
        self.collection = db.material_chat_messages

    async def list_visible(
        self, owner_id: str, material_id: str, limit: int = 100
    ) -> list[dict[str, Any]]:
        cursor = (
            self.collection.find(
                {"owner_id": owner_id, "material_id": material_id, "hidden": False}
            )
            .sort("created_at", DESCENDING)
            .limit(limit)
        )
        rows = [doc async for doc in cursor]
        return [serialize(doc) for doc in reversed(rows)]

    async def insert_many(self, docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not docs:
            return []
        result = await self.collection.insert_many(docs)
        saved: list[dict[str, Any]] = []
        for doc, inserted_id in zip(docs, result.inserted_ids, strict=True):
            doc["_id"] = inserted_id
            saved.append(serialize(doc))
        return saved

    async def update_feedback(
        self,
        owner_id: str,
        material_id: str,
        message_id: str,
        feedback: ChatFeedback,
    ) -> dict[str, Any] | None:
        oid = to_object_id(message_id)
        if oid is None:
            return None
        doc = await self.collection.find_one_and_update(
            {
                "_id": oid,
                "owner_id": owner_id,
                "material_id": material_id,
                "role": ChatRole.ASSISTANT.value,
                "hidden": False,
            },
            {"$set": {"feedback": feedback.value}},
            return_document=ReturnDocument.AFTER,
        )
        return serialize(doc)

    async def hide_thread(self, owner_id: str, material_id: str) -> int:
        result = await self.collection.update_many(
            {"owner_id": owner_id, "material_id": material_id, "hidden": False},
            {"$set": {"hidden": True}},
        )
        return result.modified_count

    async def hide_by_material(self, material_id: str) -> int:
        result = await self.collection.update_many(
            {"material_id": material_id, "hidden": False},
            {"$set": {"hidden": True}},
        )
        return result.modified_count

    async def count_billable_since(self, owner_id: str, since: datetime) -> int:
        return await self.collection.count_documents(
            {
                "owner_id": owner_id,
                "role": ChatRole.ASSISTANT.value,
                "created_at": {"$gte": since},
            }
        )
