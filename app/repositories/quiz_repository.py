import re
from dataclasses import dataclass
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.collation import Collation

from app.schemas.quiz import Category, Difficulty, QuizScope, QuizSort

SORT_FIELDS = {
    QuizSort.NEWEST: [("created_at", DESCENDING)],
    QuizSort.OLDEST: [("created_at", ASCENDING)],
    QuizSort.TITLE_ASC: [("title", ASCENDING)],
    QuizSort.TITLE_DESC: [("title", DESCENDING)],
}
NAME_SORTS = {QuizSort.TITLE_ASC, QuizSort.TITLE_DESC}

# Vietnamese alphabetical order, numbers by value so "Bài 2" comes before "Bài 10"
NAME_ORDER = Collation(locale="vi", numericOrdering=True)

# Questions are only returned when a single quiz is opened
SUMMARY_PROJECTION = {"questions": 0}


@dataclass
class QuizFilter:
    viewer_id: str
    scope: QuizScope = QuizScope.ALL
    search: str | None = None
    category: Category | None = None
    difficulty: Difficulty | None = None


def build_query(f: QuizFilter) -> dict[str, Any]:
    match f.scope:
        case QuizScope.MINE:
            query: dict[str, Any] = {"owner_id": f.viewer_id}
        case QuizScope.PUBLIC:
            query = {"is_public": True}
        case _:
            query = {"$or": [{"owner_id": f.viewer_id}, {"is_public": True}]}

    if f.search:
        query["title"] = {"$regex": re.escape(f.search), "$options": "i"}
    if f.category:
        query["categories"] = f.category.value
    if f.difficulty:
        query["difficulty"] = f.difficulty.value
    return query


def to_object_id(value: str) -> ObjectId | None:
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        return None


def serialize(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc


class QuizRepository:
    def __init__(self, db: AsyncDatabase):
        self.collection = db.quizzes

    async def get(self, quiz_id: str) -> dict[str, Any] | None:
        oid = to_object_id(quiz_id)
        if oid is None:
            return None
        return serialize(await self.collection.find_one({"_id": oid}))

    async def find(
        self, f: QuizFilter, sort: QuizSort, skip: int, limit: int
    ) -> tuple[list[dict[str, Any]], int]:
        query = build_query(f)
        collation = NAME_ORDER if sort in NAME_SORTS else None
        cursor = (
            self.collection.find(query, SUMMARY_PROJECTION, collation=collation)
            .sort(SORT_FIELDS[sort])
            .skip(skip)
            .limit(limit)
        )
        items = [serialize(doc) async for doc in cursor]
        total = await self.collection.count_documents(query)
        return items, total

    async def count_by_owner(self, owner_id: str) -> int:
        return await self.collection.count_documents({"owner_id": owner_id})

    async def insert(self, data: dict[str, Any]) -> dict[str, Any]:
        result = await self.collection.insert_one(data)
        data["_id"] = result.inserted_id
        return serialize(data)

    async def update(self, quiz_id: str, data: dict[str, Any]) -> dict[str, Any] | None:
        oid = to_object_id(quiz_id)
        if oid is None:
            return None
        doc = await self.collection.find_one_and_update(
            {"_id": oid}, {"$set": data}, return_document=ReturnDocument.AFTER
        )
        return serialize(doc)

    async def delete(self, quiz_id: str) -> bool:
        oid = to_object_id(quiz_id)
        if oid is None:
            return False
        result = await self.collection.delete_one({"_id": oid})
        return result.deleted_count == 1
