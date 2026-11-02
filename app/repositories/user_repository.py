from typing import Any

from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase


class UserRepository:
    def __init__(self, db: AsyncDatabase):
        self.collection = db.users

    async def get_by_uid(self, uid: str) -> dict[str, Any] | None:
        return await self.collection.find_one({"_id": uid})

    async def get_by_username(self, username: str) -> dict[str, Any] | None:
        return await self.collection.find_one({"username": username})

    async def insert(self, data: dict[str, Any]) -> dict[str, Any]:
        await self.collection.insert_one(data)
        return data

    async def update(self, uid: str, data: dict[str, Any]) -> dict[str, Any] | None:
        return await self.collection.find_one_and_update(
            {"_id": uid},
            {"$set": data},
            return_document=ReturnDocument.AFTER,
        )
