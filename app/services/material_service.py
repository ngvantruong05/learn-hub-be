import hashlib
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PureWindowsPath
from typing import Any

from pymongo.errors import DuplicateKeyError
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import ForbiddenError, NotFoundError
from app.repositories.material_chat_repository import MaterialChatRepository
from app.repositories.material_repository import MaterialFilter, MaterialRepository
from app.schemas.material import DownloadLink, Material, MaterialPage, MaterialSort, MaterialUpdate
from app.services.documents.cache import SourceCache
from app.services.documents.content import SourceContent
from app.services.documents.extractors import check_upload, from_file
from app.services.storage.s3_storage import FileStorage

logger = logging.getLogger(__name__)


@dataclass
class MaterialLimits:
    max_storage_bytes: int
    download_link_seconds: int
    max_pages: int


def display_name(filename: str) -> str:
    # PureWindowsPath understands both / and \, so client paths are reduced to the file name
    return PureWindowsPath(filename).stem.strip()[:200] or "Untitled"


class MaterialService:
    def __init__(
        self,
        repository: MaterialRepository,
        storage: FileStorage,
        limits: MaterialLimits,
        sources: SourceCache,
        chat_repository: MaterialChatRepository | None = None,
    ):
        self.repository = repository
        self.storage = storage
        self.limits = limits
        self.sources = sources
        self.chat_repository = chat_repository

    async def upload(
        self, owner_id: str, filename: str, data: bytes, is_public: bool
    ) -> tuple[Material, bool]:
        """Returns the material and whether it was newly stored."""
        # Checked on upload, so quizzes and chat never fail later on a too long file
        extension = await run_in_threadpool(check_upload, filename, data, self.limits.max_pages)
        content_hash = hashlib.sha256(data).hexdigest()

        existing = await self.repository.get_by_hash(owner_id, content_hash)
        if existing is not None:
            return Material.model_validate(existing), False

        used = await self.repository.total_size(owner_id)
        if used + len(data) > self.limits.max_storage_bytes:
            raise ForbiddenError("Dung lượng lưu trữ của bạn đã đầy, hãy xóa bớt tài liệu trước.")

        # Random key: the client file name never reaches the storage path
        storage_key = f"materials/{uuid.uuid4().hex}{extension}"
        await self.storage.upload(storage_key, data)

        now = datetime.now(UTC)
        try:
            doc = await self.repository.insert(
                {
                    "owner_id": owner_id,
                    "name": display_name(filename),
                    "extension": extension,
                    "size": len(data),
                    "is_public": is_public,
                    "storage_key": storage_key,
                    "content_hash": content_hash,
                    "created_at": now,
                    "updated_at": now,
                }
            )
        except DuplicateKeyError:
            # The same file was uploaded twice at once, keep the first copy only
            await self.storage.delete(storage_key)
            return Material.model_validate(
                await self.repository.get_by_hash(owner_id, content_hash)
            ), False
        except Exception:
            await self.storage.delete(storage_key)
            raise
        return Material.model_validate(doc), True

    async def get(self, material_id: str, viewer_id: str) -> Material:
        return Material.model_validate(await self._get_visible(material_id, viewer_id))

    async def search(
        self, f: MaterialFilter, sort: MaterialSort, page: int, page_size: int
    ) -> MaterialPage:
        items, total = await self.repository.find(
            f, sort, skip=(page - 1) * page_size, limit=page_size
        )
        return MaterialPage(
            items=[Material.model_validate(doc) for doc in items],
            total=total,
            page=page,
            page_size=page_size,
        )

    async def update(self, material_id: str, owner_id: str, payload: MaterialUpdate) -> Material:
        await self._get_owned(material_id, owner_id)

        data = payload.model_dump(exclude_unset=True, exclude_none=True)
        data["updated_at"] = datetime.now(UTC)
        doc = await self.repository.update(material_id, data)
        if doc is None:
            raise NotFoundError("Không tìm thấy tài liệu.")
        return Material.model_validate(doc)

    async def delete(self, material_id: str, owner_id: str) -> None:
        doc = await self._get_owned(material_id, owner_id)
        # Storage first: if it fails the record stays, so the file is never orphaned
        await self.storage.delete(doc["storage_key"])
        await self.repository.delete(material_id)
        self.sources.discard(doc["storage_key"])
        if self.chat_repository is not None:
            await self.chat_repository.hide_by_material(material_id)

    async def download_link(self, material_id: str, viewer_id: str) -> DownloadLink:
        doc = await self._get_visible(material_id, viewer_id)
        filename = Material.model_validate(doc).filename
        expires_at = int(time.time()) + self.limits.download_link_seconds
        return DownloadLink(
            url=self.storage.signed_url(doc["storage_key"], expires_at, filename),
            expires_at=datetime.fromtimestamp(expires_at, UTC),
        )

    async def load_source(self, material_id: str, viewer_id: str) -> tuple[Material, SourceContent]:
        """The material and its extracted content. The file is only downloaded and
        extracted when it was not read recently."""
        doc = await self._get_visible(material_id, viewer_id)
        material = Material.model_validate(doc)
        key = doc["storage_key"]
        source = self.sources.get(key)
        if source is None:
            data = await self.storage.download(key)
            source = await from_file(material.filename, data)
            source.cache_key = key
            self.sources.put(key, source)
        return material, source

    async def storage_used(self, owner_id: str) -> int:
        return await self.repository.total_size(owner_id)

    async def _get_visible(self, material_id: str, viewer_id: str) -> dict[str, Any]:
        doc = await self.repository.get(material_id)
        # Private materials of other users are reported as missing
        if doc is None or (doc["owner_id"] != viewer_id and not doc["is_public"]):
            raise NotFoundError("Không tìm thấy tài liệu.")
        return doc

    async def _get_owned(self, material_id: str, owner_id: str) -> dict[str, Any]:
        doc = await self._get_visible(material_id, owner_id)
        if doc["owner_id"] != owner_id:
            raise ForbiddenError("Bạn chỉ được thay đổi tài liệu của mình.")
        return doc
