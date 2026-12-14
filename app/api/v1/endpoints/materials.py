from typing import Annotated

from fastapi import APIRouter, Form, Query, Response, UploadFile, status

from app.api.deps import CurrentUser, MaterialServiceDep
from app.api.uploads import read_upload, upload_body_limit
from app.core.config import get_settings
from app.repositories.material_repository import MaterialFilter
from app.schemas.material import (
    DownloadLink,
    Material,
    MaterialPage,
    MaterialScope,
    MaterialSort,
    MaterialUpdate,
)

router = APIRouter(prefix="/materials", tags=["materials"])


@router.get("", response_model=MaterialPage)
async def search_materials(
    current_user: CurrentUser,
    service: MaterialServiceDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    scope: MaterialScope = MaterialScope.ALL,
    extension: Annotated[str | None, Query(max_length=10)] = None,
    sort: MaterialSort = MaterialSort.NEWEST,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
):
    f = MaterialFilter(viewer_id=current_user.uid, scope=scope, search=q, extension=extension)
    return await service.search(f, sort, page, page_size)


@router.post(
    "",
    response_model=Material,
    status_code=status.HTTP_201_CREATED,
    max_body_size=upload_body_limit(get_settings().max_material_mb),
)
async def upload_material(
    file: UploadFile,
    response: Response,
    current_user: CurrentUser,
    service: MaterialServiceDep,
    is_public: Annotated[bool, Form()] = False,
):
    """Stores a file. Uploading the same file again returns the existing one (status 200)."""
    data = await read_upload(file, get_settings().max_material_mb)
    material, created = await service.upload(current_user.uid, file.filename or "", data, is_public)
    if not created:
        response.status_code = status.HTTP_200_OK
    return material


@router.get("/{material_id}", response_model=Material)
async def get_material(material_id: str, current_user: CurrentUser, service: MaterialServiceDep):
    return await service.get(material_id, current_user.uid)


@router.get("/{material_id}/download", response_model=DownloadLink)
async def get_download_link(
    material_id: str, current_user: CurrentUser, service: MaterialServiceDep
):
    """Returns a short-lived link, files are never reachable through a permanent URL."""
    return await service.download_link(material_id, current_user.uid)


@router.patch("/{material_id}", response_model=Material)
async def update_material(
    material_id: str,
    payload: MaterialUpdate,
    current_user: CurrentUser,
    service: MaterialServiceDep,
):
    return await service.update(material_id, current_user.uid, payload)


@router.delete("/{material_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_material(material_id: str, current_user: CurrentUser, service: MaterialServiceDep):
    await service.delete(material_id, current_user.uid)
