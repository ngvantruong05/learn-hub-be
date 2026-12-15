import logging
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pymongo.errors import DuplicateKeyError

from app.core.exceptions import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationAppError,
)
from app.repositories.user_repository import UserRepository
from app.schemas.user import AuthUser, User, UserPreferences, UserUpdate
from app.services.storage.s3_storage import FileStorage

logger = logging.getLogger(__name__)


def avatar_content_type(data: bytes) -> str | None:
    """Type of the picture from its first bytes, the client's name and type are not trusted."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


class UserService:
    def __init__(self, repository: UserRepository, storage: FileStorage):
        self.repository = repository
        self.storage = storage

    async def get_or_create(self, auth_user: AuthUser) -> User:
        doc = await self.repository.get_by_uid(auth_user.uid)
        if doc:
            return User.model_validate(doc)

        now = datetime.now(UTC)
        try:
            doc = await self.repository.insert(
                {
                    "_id": auth_user.uid,
                    "email": auth_user.email,
                    "display_name": auth_user.name,
                    "photo_url": auth_user.picture,
                    "role": "user",
                    "preferences": UserPreferences().model_dump(),
                    "created_at": now,
                    "updated_at": now,
                }
            )
        except DuplicateKeyError:
            # The first requests of a new account can race, only one of them creates it
            doc = await self.repository.get_by_uid(auth_user.uid)
            if doc is None:
                raise
        return User.model_validate(doc)

    async def update_profile(self, uid: str, payload: UserUpdate) -> User:
        data = payload.model_dump(mode="json", exclude_unset=True)
        if not data:
            return await self._get(uid)

        old_avatar = None
        if "photo_url" in data:
            # A picture link set by hand replaces an uploaded picture
            old_avatar = await self._avatar_key(uid)
            data.update(avatar_key=None, avatar_type=None)

        if data.get("username"):
            existing = await self.repository.get_by_username(data["username"])
            if existing and existing["_id"] != uid:
                raise ConflictError("Tên người dùng này đã có người sử dụng.")

        data["updated_at"] = datetime.now(UTC)
        try:
            doc = await self.repository.update(uid, data)
        except DuplicateKeyError as e:
            raise ConflictError("Tên người dùng này đã có người sử dụng.") from e

        if doc is None:
            raise NotFoundError("Không tìm thấy người dùng.")
        await self._delete_avatar_file(old_avatar)
        return User.model_validate(doc)

    async def set_avatar(self, uid: str, data: bytes, url_path: str) -> User:
        """Stores a new profile picture, served at url_path."""
        content_type = avatar_content_type(data)
        if content_type is None:
            raise ValidationAppError("Ảnh đại diện phải là tệp JPG, PNG hoặc WEBP.")

        old_avatar = await self._avatar_key(uid)
        version = uuid4().hex
        key = f"avatars/{uid}/{version}"
        await self.storage.upload(key, data)
        # The version in the link makes apps load the new picture instead of a cached one
        user = await self._update(
            uid,
            {
                "photo_url": f"{url_path}?v={version}",
                "avatar_key": key,
                "avatar_type": content_type,
            },
        )
        await self._delete_avatar_file(old_avatar)
        return user

    async def remove_avatar(self, uid: str) -> User:
        old_avatar = await self._avatar_key(uid)
        user = await self._update(uid, {"photo_url": None, "avatar_key": None, "avatar_type": None})
        await self._delete_avatar_file(old_avatar)
        return user

    async def get_avatar(self, uid: str) -> tuple[bytes, str]:
        doc = await self.repository.get_by_uid(uid)
        if doc is None or not doc.get("avatar_key"):
            raise NotFoundError("Người dùng chưa có ảnh đại diện.")
        return await self.storage.download(doc["avatar_key"]), doc["avatar_type"]

    async def _update(self, uid: str, data: dict[str, Any]) -> User:
        doc = await self.repository.update(uid, {**data, "updated_at": datetime.now(UTC)})
        if doc is None:
            raise NotFoundError("Không tìm thấy người dùng.")
        return User.model_validate(doc)

    async def _avatar_key(self, uid: str) -> str | None:
        doc = await self.repository.get_by_uid(uid)
        return doc.get("avatar_key") if doc else None

    async def _delete_avatar_file(self, key: str | None) -> None:
        if not key:
            return
        try:
            await self.storage.delete(key)
        except ServiceUnavailableError:
            # The profile is already saved, a file left behind only takes up space
            logger.warning("Old avatar %s was not deleted", key)

    async def is_username_available(self, username: str, uid: str) -> bool:
        existing = await self.repository.get_by_username(username)
        return existing is None or existing["_id"] == uid

    async def _get(self, uid: str) -> User:
        doc = await self.repository.get_by_uid(uid)
        if doc is None:
            raise NotFoundError("Không tìm thấy người dùng.")
        return User.model_validate(doc)
