from datetime import UTC, datetime

from pymongo.errors import DuplicateKeyError

from app.core.exceptions import ConflictError, NotFoundError
from app.repositories.user_repository import UserRepository
from app.schemas.user import AuthUser, User, UserPreferences, UserUpdate


class UserService:
    def __init__(self, repository: UserRepository):
        self.repository = repository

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
        return User.model_validate(doc)

    async def is_username_available(self, username: str, uid: str) -> bool:
        existing = await self.repository.get_by_username(username)
        return existing is None or existing["_id"] == uid

    async def _get(self, uid: str) -> User:
        doc = await self.repository.get_by_uid(uid)
        if doc is None:
            raise NotFoundError("Không tìm thấy người dùng.")
        return User.model_validate(doc)
