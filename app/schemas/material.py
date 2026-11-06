from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class MaterialScope(StrEnum):
    ALL = "all"
    MINE = "mine"
    PUBLIC = "public"


class MaterialSort(StrEnum):
    NEWEST = "newest"
    OLDEST = "oldest"
    NAME_ASC = "name_asc"
    NAME_DESC = "name_desc"
    SIZE_ASC = "size_asc"
    SIZE_DESC = "size_desc"


class Material(BaseModel):
    id: str
    owner_id: str
    name: str
    extension: str
    size: int
    is_public: bool
    created_at: datetime
    updated_at: datetime

    @property
    def filename(self) -> str:
        return f"{self.name}{self.extension}"


class MaterialUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=200)
    is_public: bool | None = None


class MaterialPage(BaseModel):
    items: list[Material]
    total: int
    page: int
    page_size: int


class DownloadLink(BaseModel):
    url: str
    expires_at: datetime
