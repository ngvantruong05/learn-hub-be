from datetime import date, datetime
from enum import StrEnum

from pydantic import AliasChoices, BaseModel, Field

USERNAME_PATTERN = r"^[a-zA-Z0-9._-]{5,30}$"


class Role(StrEnum):
    USER = "user"
    ADMIN = "admin"


class Gender(StrEnum):
    MALE = "male"
    FEMALE = "female"
    OTHER = "other"


class AuthUser(BaseModel):
    uid: str
    email: str | None = None
    name: str | None = None
    picture: str | None = None


class UserPreferences(BaseModel):
    dark_mode: bool = False
    notifications: bool = True


class User(BaseModel):
    uid: str = Field(validation_alias=AliasChoices("_id", "uid"))
    email: str | None = None
    username: str | None = None
    display_name: str | None = None
    photo_url: str | None = None
    gender: Gender | None = None
    birthday: date | None = None
    role: Role = Role.USER
    preferences: UserPreferences = UserPreferences()
    created_at: datetime
    updated_at: datetime


class UserUpdate(BaseModel):
    username: str | None = Field(default=None, pattern=USERNAME_PATTERN)
    display_name: str | None = Field(default=None, min_length=1, max_length=50)
    photo_url: str | None = Field(default=None, max_length=2048, pattern=r"^https://\S+$")
    gender: Gender | None = None
    birthday: date | None = None
    preferences: UserPreferences | None = None


class UsageItem(BaseModel):
    used: int
    limit: int


class Usage(BaseModel):
    quizzes: UsageItem
    storage_bytes: UsageItem
    ai_generations_today: UsageItem


class UsernameAvailability(BaseModel):
    username: str
    available: bool
