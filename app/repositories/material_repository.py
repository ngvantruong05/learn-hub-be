import re
from dataclasses import dataclass
from typing import Any

from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from app.repositories.quiz_repository import NAME_ORDER, serialize, to_object_id
from app.schemas.material import MaterialScope, MaterialSort

SORT_FIELDS = {
    MaterialSort.NEWEST: [("created_at", DESCENDING)],
    MaterialSort.OLDEST: [("created_at", ASCENDING)],
    MaterialSort.NAME_ASC: [("name", ASCENDING)],
    MaterialSort.NAME_DESC: [("name", DESCENDING)],
    MaterialSort.SIZE_ASC: [("size", ASCENDING)],
    MaterialSort.SIZE_DESC: [("size", DESCENDING)],
}
NAME_SORTS = {MaterialSort.NAME_ASC, MaterialSort.NAME_DESC}


@dataclass
class MaterialFilter:
    viewer_id: str
    scope: MaterialScope = MaterialScope.ALL
    search: str | None = None
    extension: str | None = None


def build_query(f: MaterialFilter) -> dict[str, Any]:
    match f.scope:
        case MaterialScope.MINE:
            query: dict[str, Any] = {"owner_id": f.viewer_id}
        case MaterialScope.PUBLIC:
            query = {"is_public": True}
        case _:
            query = {"$or": [{"owner_id": f.viewer_id}, {"is_public": True}]}

    if f.search:
        query["name"] = {"$regex": re.escape(f.search), "$options": "i"}
    if f.extension:
        query["extension"] = f".{f.extension.lower().lstrip('.')}"
    return query


class MaterialRepository:
    def __init__(self, db: AsyncDatabase):
        self.collection = db.materials

    async def get(self, material_id: str) -> dict[str, Any] | None:
        oid = to_object_id(material_id)
        if oid is None:
            return None
        return serialize(await self.collection.find_one({"_id": oid}))

    async def get_by_hash(self, owner_id: str, content_hash: str) -> dict[str, Any] | None:
        doc = await self.collection.find_one({"owner_id": owner_id, "content_hash": content_hash})
        return serialize(doc)

    async def find(
        self, f: MaterialFilter, sort: MaterialSort, skip: int, limit: int
    ) -> tuple[list[dict[str, Any]], int]:
        query = build_query(f)
        collation = NAME_ORDER if sort in NAME_SORTS else None
        cursor = (
            self.collection.find(query, collation=collation)
            .sort(SORT_FIELDS[sort])
            .skip(skip)
            .limit(limit)
        )
        items = [serialize(doc) async for doc in cursor]
        return items, await self.collection.count_documents(query)

    async def total_size(self, owner_id: str) -> int:
        cursor = await self.collection.aggregate(
            [
                {"$match": {"owner_id": owner_id}},
                {"$group": {"_id": None, "total": {"$sum": "$size"}}},
            ]
        )
        rows = await cursor.to_list(length=1)
        return rows[0]["total"] if rows else 0

    async def insert(self, data: dict[str, Any]) -> dict[str, Any]:
        result = await self.collection.insert_one(data)
        data["_id"] = result.inserted_id
        return serialize(data)

    async def update(self, material_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
        doc = await self.collection.find_one_and_update(
            {"_id": to_object_id(material_id)},
            {"$set": data},
            return_document=ReturnDocument.AFTER,
        )
        return serialize(doc)

    async def delete(self, material_id: str) -> bool:
        result = await self.collection.delete_one({"_id": to_object_id(material_id)})
        return result.deleted_count == 1
